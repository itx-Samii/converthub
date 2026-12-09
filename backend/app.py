import asyncio
from html import escape
from ipaddress import ip_address
import shutil
import json
import logging
from pathlib import Path, PurePosixPath
import re
from tempfile import TemporaryFile
import time
from urllib.parse import quote, urlsplit
from zipfile import ZIP_STORED, ZipFile

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import engines
from backend.auth import attach_account_routes, ensure_guest, get_session
from backend.settings import Config
from backend.storage import Database, new_id

LOG = logging.getLogger("converthub")
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
COOKIE = "converthub_session"
CHUNK = 1024 * 1024
MAX_BATCH = 20
ID = re.compile(r"[a-f0-9]{32}")
EXTENSION = re.compile(r"[a-z0-9]{1,12}")
ACTIVE = ("queued", "running")


class JobRequest(BaseModel):
    tool: str = Field(min_length=1, max_length=80)
    file_ids: list[str] = Field(min_length=1, max_length=MAX_BATCH)
    output: str = Field(min_length=1, max_length=12)
    settings: dict = Field(default_factory=dict, max_length=30)


class ZipRequest(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=MAX_BATCH)


class LimitChanges(BaseModel):
    upload_bytes: int | None = Field(default=None, ge=1024)
    retention_seconds: int | None = Field(default=None, ge=60, le=86400)
    rate_limit: int | None = Field(default=None, ge=5, le=2000)
    disabled_tools: list[str] | None = Field(default=None, max_length=100)


class UserChanges(BaseModel):
    disabled: bool


def missing():
    raise HTTPException(404, "This item is unavailable or has expired.")


def validate_id(value):
    if not ID.fullmatch(value):
        missing()


def clean_filename(value):
    value = PurePosixPath((value or "upload").replace("\\", "/")).name
    value = "".join(char for char in value if char.isprintable() and char not in "\u202e\u202d")
    if len(value) > 200:
        stem, dot, suffix = value.rpartition(".")
        value = f"{stem[:180]}{dot}{suffix[:18]}" if dot else value[:200]
    return value.strip(" .") or "upload"


def owner(request):
    return request.state.session["owner"]


def job_view(row):
    result = {
        "id": row["id"], "name": row["name"], "tool": row["tool"], "status": row["status"],
        "error": row["error"], "created": row["created"], "updated": row["updated"],
        "expires_at": row["expires"], "output": row["output"],
    }
    if row["status"] == "succeeded":
        result.update(filename=row["name"], download_url=f"/api/jobs/{row['id']}/download")
    return result


def job_for(sql, request, job_id):
    validate_id(job_id)
    row = sql("SELECT * FROM jobs WHERE id=? AND owner=? AND expires>?",
              (job_id, owner(request), time.time())).fetchone()
    if row is None:
        missing()
    return row


def available_outputs(format, blocked):
    options = engines.compatible(format)
    if not blocked:
        return options
    return [output for output in options if engines.route_tool(format, output) not in blocked]


def enabled_tools(db, sql):
    blocked = set(db.limits(sql)["disabled_tools"])
    return [tool for tool in engines.catalog() if tool["id"] not in blocked]


def stream_file(source):
    with source:
        while block := source.read(CHUNK):
            yield block


def attachment(name):
    return f"attachment; filename*=UTF-8''{quote(name, safe='')}"


def admin(request, config, sql):
    session = request.state.session
    row = sql("SELECT * FROM accounts WHERE id=?", (session["account"],)).fetchone()
    if not row or not row["verified"] or row["disabled"] or row["email"] != config.admin_email:
        raise HTTPException(403, "Administrator access is required.")
    return row


def create_app(config=None):
    config = config or Config()
    db = Database(config)
    app = FastAPI(title="ConvertHub API", version="1.0.0", docs_url=None,
                  redoc_url=None, openapi_url="/api/openapi.json")
    app.state.store = db
    if config.origin:
        public_host = urlsplit(config.origin).hostname
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[public_host, "127.0.0.1", "localhost"],
                           www_redirect=False)
    if (FRONTEND / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _exc):
        return JSONResponse({"detail": "The request fields are invalid."}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        LOG.error("Unhandled %s on %s", type(exc).__name__, request.method)
        response = JSONResponse({"detail": "ConvertHub could not complete the request."}, 500)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.middleware("http")
    async def protections(request, call_next):
        path = request.url.path
        api = path.startswith("/api/")
        changing = request.method not in {"GET", "HEAD", "OPTIONS"}
        session_required = api and path not in {"/api/health", "/api/docs", "/api/openapi.json", "/api/catalog"}
        response = None
        if changing and api:
            origin = request.headers.get("origin")
            expected = config.origin or f"{request.url.scheme}://{request.url.netloc}"
            if (origin and origin != expected) or request.headers.get("sec-fetch-site") == "cross-site":
                response = JSONResponse({"detail": "Cross-site requests are prohibited."}, 403)
            else:
                max_body = config.max_upload_bytes + 256 * 1024 if path == "/api/files" else 64 * 1024
                length = request.headers.get("content-length")
                if length is None and (request.headers.get("content-type") or request.headers.get("transfer-encoding")):
                    response = JSONResponse({"detail": "A Content-Length is required."}, 411)
                elif length is not None and (not length.isdecimal() or len(length) > 12 or int(length) > max_body):
                    response = JSONResponse({"detail": "The request exceeds the size limit."}, 413)
        if response is None:
            if session_required:
                from starlette.concurrency import run_in_threadpool
                token = request.cookies.get(COOKIE, "")
                request.state.session, new_token = await run_in_threadpool(get_session, db, token)
                request.state.cookie = new_token
                request.state.address = request.client.host if request.client else "unknown"
                if config.trust_proxy and request.headers.get("x-converthub-client"):
                    try:
                        request.state.address = str(ip_address(request.headers["x-converthub-client"]))
                    except ValueError:
                        pass
                if changing and request.method == "POST":
                    with db.tx() as sql:
                        rate = db.limits(sql)["rate_limit"]
                    if not await run_in_threadpool(db.mark_rate, f"write:{request.state.address}", rate):
                        response = JSONResponse({"detail": "Too many requests. Try again shortly."}, 429,
                                                headers={"Retry-After": "60"})
            if response is None:
                response = await call_next(request)
            if session_required and request.state.cookie is not None:
                if request.state.cookie:
                    response.set_cookie(COOKIE, request.state.cookie, httponly=True, secure=config.cookie_secure,
                                        samesite="lax", max_age=30 * 86400, path="/")
                else:
                    response.delete_cookie(COOKIE, path="/", httponly=True, secure=config.cookie_secure,
                                           samesite="lax")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        csp = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; "
        csp += "style-src 'self' 'unsafe-inline'; " if path == "/api/docs" else "style-src 'self'; "
        response.headers["Content-Security-Policy"] = csp + "img-src 'self' blob: data:; media-src 'self' blob:; font-src 'self'"
        if api or path in {"/account", "/admin"}:
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @app.get("/api/docs", response_class=HTMLResponse, include_in_schema=False)
    def api_docs():
        schema = app.openapi()
        rows = []
        for path, operations in schema["paths"].items():
            route = escape(path)
            for method, operation in operations.items():
                title = escape(operation.get("summary", ""))
                ref = operation.get("requestBody", {}).get("content", {})
                formats = ", ".join(ref) or "—"
                rows.append(f"<tr><td><code>{method.upper()}</code></td><td><code>{route}</code></td>"
                            f"<td>{title}</td><td>{escape(formats)}</td></tr>")
        table = "".join(rows)
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ConvertHub API</title>
<style>body{{font:1rem system-ui,sans-serif;padding:2rem;max-width:68rem;margin:auto}}
table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:.65rem;
border-bottom:1px solid #999}}main{{overflow:auto}}@media(prefers-color-scheme:dark)
{{body{{background:#151b18;color:#f5f7f6}}a{{color:#a0ebc4}}}}</style></head><body>
<a href="/">ConvertHub</a><main><h1>ConvertHub API</h1>
<p>Start a guest session with <code>GET /api/session</code> and retain its session cookie.
Upload using multipart form data with the field <code>file</code>. JSON requests use
<code>Content-Type: application/json</code>.</p>
<p><a href="/api/openapi.json">Download the OpenAPI schema</a></p>
<table><thead><tr><th scope="col">Method</th><th scope="col">Endpoint</th><th scope="col">Operation</th>
<th scope="col">Request body</th></tr></thead><tbody>{table}</tbody></table></main></body></html>"""

    @app.get("/api/health")
    def health():
        try:
            with db.tx() as sql:
                alive = sql("SELECT COUNT(*) AS total FROM workers WHERE seen>?",
                            (time.time() - 60,)).fetchone()["total"]
            if db.redis is not None:
                db.redis.ping()
        except Exception as exc:
            LOG.warning("Service health check failed: %s", type(exc).__name__)
            return JSONResponse({"status": "unavailable", "workers": 0}, 503)
        return {"status": "ok" if alive else "degraded", "workers": alive}

    @app.get("/api/session")
    def prepare_session(request: Request):
        if not request.state.session["token"]:
            if not db.mark_rate(f"guest-session:{request.state.address}", 60):
                raise HTTPException(429, "Too many new sessions. Try again shortly.")
            ensure_guest(request, db)
        return {"ok": True}

    @app.get("/api/catalog")
    def catalog():
        with db.tx() as sql:
            limits = db.limits(sql)
            return {"tools": enabled_tools(db, sql), "max_upload_bytes": limits["upload_bytes"],
                    "retention_seconds": limits["retention_seconds"]}

    @app.post("/api/files", status_code=201, openapi_extra={
        "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
            "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}
        }}}}
    })
    async def upload(request: Request):
        from starlette.concurrency import run_in_threadpool

        with db.tx() as sql:
            limits = db.limits(sql)
            if not sql("SELECT id FROM workers WHERE seen>? LIMIT 1", (time.time()-60,)).fetchone():
                raise HTTPException(503, "A processing worker is unavailable.")
        if shutil.disk_usage(config.assets).free < max(limits["upload_bytes"] * 2, 128 * 1024 * 1024):
            raise HTTPException(507, "Temporary storage is full. Try again later.")
        now = time.time()
        file_id = new_id()
        destination = config.assets / file_id
        registered = False
        try:
            async with request.form(max_files=1, max_fields=0, max_part_size=1024) as form:
                selected = form.get("file")
                if not isinstance(selected, UploadFile):
                    raise HTTPException(422, "Choose a file to upload.")
                display_name = clean_filename(selected.filename)
                size = 0
                with destination.open("xb") as stream:
                    while block := await selected.read(CHUNK):
                        size += len(block)
                        if size > limits["upload_bytes"]:
                            raise HTTPException(413, "This file exceeds the upload limit.")
                        await run_in_threadpool(stream.write, block)
                if size == 0:
                    raise HTTPException(422, "The selected file is empty.")
            ensure_guest(request, db)
            with db.tx(write=True) as sql:
                queued = sql("SELECT COUNT(*) AS total FROM files WHERE state IN ('pending','inspecting')").fetchone()
                held = sql("SELECT COUNT(*) AS total FROM files WHERE owner=?", (owner(request),)).fetchone()
                if queued["total"] >= config.max_queue or held["total"] >= 3 * MAX_BATCH:
                    raise HTTPException(429, "The upload queue is full. Try again after processing finishes.")
                sql("""INSERT INTO files(id,owner,name,size,state,created,expires)
                    VALUES (?,?,?,?,'pending',?,?)""",
                    (file_id, owner(request), display_name, size, now, now + limits["retention_seconds"]))
                registered = True
            cutoff = time.monotonic() + min(40, config.engine_timeout + 10)
            while time.monotonic() < cutoff:
                with db.tx() as sql:
                    row = sql("SELECT * FROM files WHERE id=?", (file_id,)).fetchone()
                if row is None:
                    missing()
                if row["state"] == "ready":
                    return {"id": file_id, "name": display_name, "size": size, "format": row["format"],
                            "outputs": available_outputs(row["format"], limits["disabled_tools"]), "expires_at": row["expires"]}
                if row["state"] == "invalid":
                    raise HTTPException(422, row["error"] or "This file format is invalid or unsupported.")
                await asyncio.sleep(0.18)
            raise HTTPException(503, "File inspection took too long. Try again.")
        except BaseException:
            if registered:
                with db.tx(write=True) as sql:
                    db.remove_file(sql, file_id)
            else:
                destination.unlink(missing_ok=True)
            raise

    @app.delete("/api/files/{file_id}", status_code=204)
    def delete_file(request: Request, file_id: str):
        validate_id(file_id)
        with db.tx(write=True) as sql:
            if not sql("SELECT id FROM files WHERE id=? AND owner=?", (file_id, owner(request))).fetchone():
                missing()
            db.remove_file(sql, file_id)

    @app.post("/api/jobs", status_code=202)
    def create_job(request: Request, spec: JobRequest):
        if not EXTENSION.fullmatch(spec.output) or len(set(spec.file_ids)) != len(spec.file_ids):
            raise HTTPException(422, "Choose a valid output and distinct source files.")
        for file_id in spec.file_ids:
            validate_id(file_id)
        now = time.time()
        job_id = new_id()
        with db.tx(write=True) as sql:
            allowed = {item["id"]: item for item in enabled_tools(db, sql)}
            tool = allowed.get(spec.tool)
            if not tool:
                raise HTTPException(422, "The selected tool is unavailable.")
            if len(spec.file_ids) > 1 and not tool["multiple"]:
                raise HTTPException(422, "Run this tool separately for each file.")
            if not sql("SELECT id FROM workers WHERE seen>? LIMIT 1", (now-60,)).fetchone():
                raise HTTPException(503, "A processing worker is unavailable.")
            sources = []
            for file_id in spec.file_ids:
                row = sql("SELECT * FROM files WHERE id=? AND owner=? AND state='ready' AND expires>?",
                          (file_id, owner(request), now)).fetchone()
                if row is None:
                    missing()
                sources.append(row)
            queued = sql("SELECT COUNT(*) AS total FROM jobs WHERE status IN ('queued','running')").fetchone()
            if queued["total"] >= config.max_queue:
                raise HTTPException(429, "The conversion queue is full. Try again shortly.")
            formats = [source["format"] for source in sources]
            if spec.tool == "convert" and spec.output not in available_outputs(
                formats[0], db.limits(sql)["disabled_tools"]
            ):
                raise HTTPException(422, "The selected output is unavailable for that input.")
            intensive_categories = {"video", "audio", "ocr", "document", "presentation", "ebook"}
            intensive_pdf_tools = {"flatten-pdf", "redact-pdf", "pdf-to-jpg", "pdf-to-png",
                                   "word-to-pdf", "powerpoint-to-pdf", "pdf-to-powerpoint", "pdf-to-excel"}
            adapter_id = engines.route_tool(formats[0], spec.output) if spec.tool == "convert" else spec.tool
            adapter = allowed[adapter_id]
            queue = ("intensive" if adapter["category"].casefold() in intensive_categories
                     or adapter_id in intensive_pdf_tools else "standard")
            try:
                settings = engines.validate(spec.tool, formats, spec.output, spec.settings)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            title = sources[0]["name"]
            stem = title.rsplit(".", 1)[0] if "." in title else title
            filename = f"{stem}.{spec.output}"
            expires = min(now + db.limits(sql)["retention_seconds"], *(source["expires"] for source in sources))
            sql("""INSERT INTO jobs(id,owner,tool,output,settings,name,status,created,updated,expires,queue)
                VALUES (?,?,?,?,?,?,'queued',?,?,?,?)""", (job_id, owner(request), spec.tool, spec.output,
                db.encrypt_settings(settings), filename, now, now, expires, queue))
            for position, file_id in enumerate(spec.file_ids):
                sql("INSERT INTO job_files VALUES (?,?,?)", (job_id, file_id, position))
            return job_view(job_for(sql, request, job_id))

    @app.get("/api/jobs")
    def jobs(request: Request):
        with db.tx() as sql:
            return {"jobs": [job_view(job) for job in sql("""SELECT * FROM jobs WHERE owner=? AND expires>?
                ORDER BY created DESC LIMIT 100""", (owner(request), time.time()))]}

    @app.get("/api/jobs/{job_id}")
    def get_job(request: Request, job_id: str):
        with db.tx() as sql:
            return job_view(job_for(sql, request, job_id))

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(request: Request, job_id: str):
        with db.tx(write=True) as sql:
            job = job_for(sql, request, job_id)
            if job["status"] not in ACTIVE and job["status"] != "cancelled":
                raise HTTPException(409, "This job has already finished.")
            if job["status"] in ACTIVE:
                sql("UPDATE jobs SET status='cancelled',lease=NULL,updated=? WHERE id=?", (time.time(), job_id))
            return job_view(job_for(sql, request, job_id))

    @app.post("/api/jobs/{job_id}/retry")
    def retry(request: Request, job_id: str):
        with db.tx(write=True) as sql:
            job = job_for(sql, request, job_id)
            if job["status"] not in {"failed", "cancelled"} or job["attempts"] >= 5:
                raise HTTPException(409, "This job cannot be retried.")
            if sql("SELECT COUNT(*) AS total FROM jobs WHERE status IN ('queued','running')").fetchone()["total"] >= config.max_queue:
                raise HTTPException(429, "The conversion queue is full. Try again shortly.")
            if job["tool"] not in {tool["id"] for tool in enabled_tools(db, sql)}:
                raise HTTPException(409, "This conversion tool is unavailable.")
            if job["tool"] == "convert":
                source = sql("""SELECT f.format FROM files f JOIN job_files jf ON f.id=jf.file
                                WHERE jf.job=? AND f.expires>?""", (job_id, time.time())).fetchone()
                if not source or job["output"] not in available_outputs(
                    source["format"], db.limits(sql)["disabled_tools"]
                ):
                    raise HTTPException(409, "This conversion output is unavailable.")
            sql("UPDATE jobs SET status='queued',error=NULL,lease=NULL,updated=? WHERE id=?",
                (time.time(), job_id))
            return job_view(job_for(sql, request, job_id))

    @app.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(request: Request, job_id: str):
        with db.tx(write=True) as sql:
            db.remove_job(sql, job_for(sql, request, job_id))

    def open_result(job):
        if job["status"] != "succeeded":
            raise HTTPException(409, "This output is still unavailable.")
        try:
            return (config.results / job["result"]).open("rb")
        except FileNotFoundError:
            missing()

    @app.get("/api/jobs/{job_id}/download")
    def download(request: Request, job_id: str):
        with db.tx() as sql:
            job = job_for(sql, request, job_id)
            source = open_result(job)
        return StreamingResponse(stream_file(source), media_type="application/octet-stream", headers={
            "Content-Disposition": attachment(job["name"]), "Content-Length": str(job["size"])
        })

    @app.post("/api/downloads")
    def zip_download(request: Request, body: ZipRequest):
        if len(set(body.job_ids)) != len(body.job_ids):
            raise HTTPException(422, "Choose distinct job outputs.")
        stack = []
        archive = TemporaryFile(dir=config.storage)
        try:
            with db.tx() as sql:
                rows = [job_for(sql, request, job_id) for job_id in body.job_ids]
                if sum(job["size"] for job in rows) > 512 * 1024 * 1024:
                    raise HTTPException(413, "The selected outputs exceed the ZIP size limit.")
                for job in rows:
                    stack.append(open_result(job))
            with ZipFile(archive, "w", ZIP_STORED) as bundle:
                used = set()
                for index, (job, source) in enumerate(zip(rows, stack), 1):
                    filename = job["name"]
                    while filename.casefold() in used:
                        filename = f"{index}-{filename}"
                    used.add(filename.casefold())
                    with bundle.open(filename, "w") as entry:
                        for block in stream_file(source):
                            entry.write(block)
            size = archive.tell()
            archive.seek(0)
        except BaseException:
            archive.close()
            raise
        finally:
            for source in stack:
                source.close()
        return StreamingResponse(stream_file(archive), media_type="application/zip", headers={
            "Content-Disposition": attachment("converthub-outputs.zip"), "Content-Length": str(size)
        })

    @app.get("/api/admin")
    def stats(request: Request):
        with db.tx() as sql:
            admin(request, config, sql)
            counts = sql("SELECT status,COUNT(*) AS total FROM jobs GROUP BY status")
            top = sql("SELECT tool,COUNT(*) AS count FROM jobs GROUP BY tool ORDER BY count DESC LIMIT 15")
            errors = sql("""SELECT tool,COUNT(*) AS count FROM jobs WHERE status='failed'
                         GROUP BY tool ORDER BY count DESC LIMIT 12""")
            workers = sql("SELECT id,seen,task FROM workers WHERE seen>?", (time.time() - 60,)).fetchall()
            users = sql("SELECT id,email,verified,disabled FROM accounts ORDER BY created DESC LIMIT 200")
            storage = sum(sql(f"SELECT COALESCE(SUM(size),0) AS total FROM {table}").fetchone()["total"]
                          for table in ("jobs", "files"))
            return {
                "health": "ok" if workers else "degraded",
                "jobs": {row["status"]: row["total"] for row in counts},
                "tools": [dict(row) for row in top],
                "failed_tools": [dict(row) for row in errors],
                "workers": [{"id": row["id"], "seen": row["seen"], "busy": bool(row["task"])} for row in workers],
                "users": [{**dict(row), "admin": row["email"] == config.admin_email} for row in users],
                "storage_bytes": storage, "limits": db.limits(sql),
            }

    @app.patch("/api/admin/users/{user_id}")
    def manage_user(request: Request, user_id: str, body: UserChanges):
        validate_id(user_id)
        with db.tx(write=True) as sql:
            current = admin(request, config, sql)
            if current["id"] == user_id:
                raise HTTPException(409, "This administrator account cannot disable itself.")
            result = sql("UPDATE accounts SET disabled=? WHERE id=?", (int(body.disabled), user_id))
            if not result.rowcount:
                missing()
            if body.disabled:
                sql("DELETE FROM sessions WHERE account=?", (user_id,))
        return {"id": user_id, "disabled": body.disabled}

    @app.patch("/api/admin/settings")
    def change_settings(request: Request, body: LimitChanges):
        updates = body.model_dump(exclude_none=True)
        with db.tx(write=True) as sql:
            admin(request, config, sql)
            if updates.get("upload_bytes", 0) > config.max_upload_bytes:
                raise HTTPException(422, "The requested upload limit exceeds the deployment ceiling.")
            if not set(updates.get("disabled_tools", [])) <= {tool["id"] for tool in engines.catalog()}:
                raise HTTPException(422, "One or more tool IDs are unavailable.")
            for key, value in updates.items():
                sql("INSERT INTO settings VALUES (?,?) ON CONFLICT (key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(value)))
            return db.limits(sql)

    attach_account_routes(app, db, config)
    attach_pages(app, db, config)
    return app


def attach_pages(app, db, config):
    def origin(request):
        return config.origin or f"{request.url.scheme}://{request.url.netloc}"

    def page(request, tool=None, private=None):
        title = f"{tool['title']} | ConvertHub" if tool else "ConvertHub — One place for all your files"
        desc = tool["description"] if tool else "Convert and organize your files with private, self-hosted conversion tools."
        if private:
            title = f"{private} | ConvertHub"
        url = origin(request) + ("/" if request.url.path == "/tools/convert" else request.url.path)
        head = f"""<title>{escape(title)}</title>
<meta name="description" content="{escape(desc)}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(desc)}">
<meta property="og:url" content="{escape(url)}">"""
        if private:
            head += '<meta name="robots" content="noindex,nofollow">'
        else:
            schem = json.dumps({"@context": "https://schema.org", "@type": "WebApplication",
                               "name": title, "description": desc, "url": url,
                               "applicationCategory": "UtilitiesApplication", "operatingSystem": "Any"})
            schem = schem.replace("<", "\\u003c")
            head += f'<link rel="canonical" href="{escape(url)}"><script type="application/ld+json">{schem}</script>'
        template = FRONTEND / "index.html"
        if not template.is_file():
            raise HTTPException(503, "The web interface is unavailable.")
        return HTMLResponse(template.read_text().replace("<!--SEO-->", head))

    @app.get("/", include_in_schema=False)
    def home(request: Request):
        return page(request)

    @app.get("/tools/{tool_id}", include_in_schema=False)
    def tool_page(request: Request, tool_id: str):
        with db.tx() as sql:
            selected = next((tool for tool in enabled_tools(db, sql) if tool["id"] == tool_id), None)
        if not selected:
            missing()
        return page(request, selected)

    @app.get("/account", include_in_schema=False)
    def account(request: Request):
        return page(request, private="Account")

    @app.get("/admin", include_in_schema=False)
    def admin_page(request: Request):
        return page(request, private="Administration")

    @app.get("/robots.txt", include_in_schema=False)
    def robots(request: Request):
        return PlainTextResponse(f"User-agent: *\nDisallow: /api/\nDisallow: /account\nDisallow: /admin\n"
                                 f"Sitemap: {origin(request)}/sitemap.xml\n")

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap(request: Request):
        with db.tx() as sql:
            paths = ["/"] + [f"/tools/{tool['id']}" for tool in enabled_tools(db, sql) if tool["id"] != "convert"]
        items = "".join(f"<url><loc>{escape(origin(request) + path)}</loc></url>" for path in paths)
        return Response(f'<?xml version="1.0" encoding="utf-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>',
                        media_type="application/xml")


app = create_app()
