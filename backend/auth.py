import hashlib
import hmac
import json
import logging
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from urllib.parse import quote

from fastapi import BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

from backend.settings import env
from backend.storage import digest, new_id

LOG = logging.getLogger("converthub.account")
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")
SESSION_TTL = 30 * 86400
TOKEN_TTL = 1800


class EmailBody(BaseModel):
    email: str = Field(max_length=254)


class Credentials(EmailBody):
    password: str = Field(min_length=12, max_length=128)


class PasswordBody(BaseModel):
    password: str = Field(max_length=128)


class TokenBody(BaseModel):
    token: str = Field(min_length=32, max_length=96)


class ResetBody(TokenBody, PasswordBody):
    password: str = Field(min_length=12, max_length=128)


class Preferences(BaseModel):
    theme: str | None = Field(default=None, pattern=r"^(light|dark|system)$")
    favorites: list[str] | None = Field(default=None, max_length=100)
    recent: list[str] | None = Field(default=None, max_length=25)


def issue_session(sql, owner, account=None):
    token = secrets.token_urlsafe(32)
    data = {"token": digest(token), "owner": owner, "account": account, "expires": time.time() + SESSION_TTL}
    sql("INSERT INTO sessions VALUES (?,?,?,?)", tuple(data.values()))
    return data, token


def get_session(db, token):
    hashed = digest(token) if len(token) <= 96 else ""
    if hashed:
        with db.tx() as sql:
            row = sql("""SELECT s.* FROM sessions s LEFT JOIN accounts a ON s.account=a.id
                WHERE s.token=? AND s.expires>? AND (s.account IS NULL OR a.disabled=0)""",
                (hashed, time.time())).fetchone()
        if row:
            return dict(row), None
    return {"token": "", "owner": new_id(), "account": None}, None


def ensure_guest(request, db):
    if request.state.session["token"]:
        return
    with db.tx(write=True) as sql:
        data, token = issue_session(sql, request.state.session["owner"])
    request.state.session = data
    request.state.cookie = token


def key_for_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2)


def encode_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{key_for_password(password, salt).hex()}"


def check_password(password, coded):
    salt, _, expected = coded.partition(":")
    return hmac.compare_digest(key_for_password(password, bytes.fromhex(salt)).hex(), expected)


def email_of(raw):
    normalized = raw.strip().lower()
    if not EMAIL.fullmatch(normalized):
        raise HTTPException(422, "Enter a valid email address.")
    return normalized


def user_view(user, config):
    if not user:
        return None
    verified = bool(user["verified"])
    return {"email": user["email"], "verified": verified, "admin": verified and user["email"] == config.admin_email,
            "preferences": json.loads(user["preferences"])}


def view_account(sql, request):
    return sql("SELECT * FROM accounts WHERE id=? AND disabled=0",
               (request.state.session["account"],)).fetchone()


def sign_in(sql, request, account):
    guest = request.state.session
    if guest["account"] is None and guest["token"]:
        sql("UPDATE files SET owner=? WHERE owner=?", (account, guest["owner"]))
        sql("UPDATE jobs SET owner=? WHERE owner=?", (account, guest["owner"]))
    if guest["token"]:
        sql("DELETE FROM sessions WHERE token=?", (guest["token"],))
    data, token = issue_session(sql, account, account)
    request.state.session = data
    request.state.cookie = token


def create_token(sql, account, kind):
    value = secrets.token_urlsafe(32)
    sql("DELETE FROM tokens WHERE account=? AND kind=?", (account, kind))
    sql("INSERT INTO tokens VALUES (?,?,?,?)", (digest(value), account, kind, time.time() + TOKEN_TTL))
    return value


def send_mail(email, action, url):
    host = env("SMTP_HOST", "")
    sender = env("SMTP_FROM", "")
    if not host or not sender:
        return
    mode = env("SMTP_MODE", "starttls")
    try:
        if mode not in {"starttls", "tls", "plain"}:
            raise ValueError("invalid SMTP mode")
        message = EmailMessage()
        message["From"] = sender
        message["To"] = email
        message["Subject"] = f"ConvertHub — {action}"
        message.set_content(f"{action} using this link. It expires in 30 minutes.\n\n{url}\n")
        default_port = "465" if mode == "tls" else "587"
        port = int(env("SMTP_PORT", default_port))
        context = ssl.create_default_context()
        smtp = (smtplib.SMTP_SSL(host, port, timeout=8, context=context) if mode == "tls"
                else smtplib.SMTP(host, port, timeout=8))
        with smtp:
            if mode == "starttls":
                smtp.starttls(context=context)
            if env("SMTP_USERNAME"):
                smtp.login(env("SMTP_USERNAME"), env("SMTP_PASSWORD", ""))
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError):
        LOG.warning("A transactional email could not be delivered.")


def attach_account_routes(app, db, config):
    dummy = "30" * 16 + ":" + "0" * 64

    def mail_ready():
        return bool(env("SMTP_HOST") and env("SMTP_FROM") and config.origin)

    def schedule(tasks, sql, account, kind):
        text = "Verify your email" if kind == "verify" else "Reset your password"
        token = create_token(sql, account["id"], kind)
        tasks.add_task(send_mail, account["email"], text,
                       f"{config.origin}/account#{kind}={quote(token)}")

    def limit_account(request, operation, email):
        if not db.mark_rate(f"account:{operation}:{email}:{request.state.address}", 6, 300):
            raise HTTPException(429, "Too many account attempts. Try again later.")

    @app.get("/api/account")
    def account(request: Request):
        with db.tx() as sql:
            return {"user": user_view(view_account(sql, request), config), "mail_available": mail_ready()}

    @app.post("/api/account/register", status_code=201)
    def register(request: Request, body: Credentials, tasks: BackgroundTasks):
        email = email_of(body.email)
        limit_account(request, "register", email)
        coded = encode_password(body.password)
        account_id = new_id()
        with db.tx(write=True) as sql:
            if sql("SELECT id FROM accounts WHERE email=?", (email,)).fetchone():
                raise HTTPException(409, "An account already uses this email.")
            sql("INSERT INTO accounts(id,email,password,created) VALUES (?,?,?,?)",
                (account_id, email, coded, time.time()))
            sign_in(sql, request, account_id)
            row = view_account(sql, request)
            if mail_ready():
                schedule(tasks, sql, row, "verify")
            return {"user": user_view(row, config), "mail_available": mail_ready()}

    @app.post("/api/account/login")
    def login(request: Request, body: Credentials):
        email = email_of(body.email)
        limit_account(request, "login", email)
        with db.tx() as sql:
            row = sql("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()
        if not check_password(body.password, row["password"] if row else dummy) or not row or row["disabled"]:
            raise HTTPException(401, "The email or password is incorrect.")
        with db.tx(write=True) as sql:
            current = sql("SELECT * FROM accounts WHERE id=? AND disabled=0 AND password=?",
                          (row["id"], row["password"])).fetchone()
            if not current:
                raise HTTPException(401, "The email or password is incorrect.")
            sign_in(sql, request, current["id"])
            return {"user": user_view(current, config), "mail_available": mail_ready()}

    @app.post("/api/account/logout")
    def logout(request: Request):
        with db.tx(write=True) as sql:
            sql("DELETE FROM sessions WHERE token=?", (request.state.session["token"],))
        request.state.cookie = ""
        return {"user": None}

    @app.post("/api/account/resend-verification")
    def resend(request: Request, tasks: BackgroundTasks):
        if not mail_ready():
            raise HTTPException(503, "Account email delivery is unavailable.")
        with db.tx() as sql:
            row = view_account(sql, request)
        if not row:
            raise HTTPException(401, "Sign in to verify your account.")
        limit_account(request, "verify", row["email"])
        if not row["verified"]:
            with db.tx(write=True) as sql:
                schedule(tasks, sql, row, "verify")
        return {"ok": True}

    @app.post("/api/account/request-reset")
    def request_reset(request: Request, body: EmailBody, tasks: BackgroundTasks):
        if not mail_ready():
            raise HTTPException(503, "Account email delivery is unavailable.")
        email = email_of(body.email)
        limit_account(request, "reset", email)
        with db.tx(write=True) as sql:
            row = sql("SELECT * FROM accounts WHERE email=? AND disabled=0", (email,)).fetchone()
            if row:
                schedule(tasks, sql, row, "reset")
        return {"ok": True}

    def redeem(sql, token, kind):
        hashed = digest(token)
        row = sql("""SELECT a.* FROM tokens t JOIN accounts a ON a.id=t.account
                    WHERE t.token=? AND t.kind=? AND t.expires>? AND a.disabled=0""",
                  (hashed, kind, time.time())).fetchone()
        if not row:
            raise HTTPException(422, "This link is invalid or has expired.")
        sql("DELETE FROM tokens WHERE token=?", (hashed,))
        return row

    @app.post("/api/account/reset")
    def reset_password(request: Request, body: ResetBody):
        coded = encode_password(body.password)
        with db.tx(write=True) as sql:
            row = redeem(sql, body.token, "reset")
            sql("UPDATE accounts SET password=? WHERE id=?", (coded, row["id"]))
            sql("DELETE FROM sessions WHERE account=?", (row["id"],))
        request.state.cookie = ""
        return {"ok": True}

    @app.post("/api/account/verify")
    def verify(request: Request, body: TokenBody):
        with db.tx(write=True) as sql:
            row = redeem(sql, body.token, "verify")
            sql("UPDATE accounts SET verified=1 WHERE id=?", (row["id"],))
            return {"ok": True, "user": user_view(view_account(sql, request), config)}

    @app.patch("/api/account/preferences")
    def preferences(request: Request, body: Preferences):
        values = body.model_dump(exclude_none=True)
        for name in ("favorites", "recent"):
            if name in values and not all(re.fullmatch(r"[a-z0-9-]{1,80}", item) for item in values[name]):
                raise HTTPException(422, "The tool preferences contain invalid values.")
        with db.tx(write=True) as sql:
            row = view_account(sql, request)
            if not row:
                raise HTTPException(401, "Sign in to save account preferences.")
            prefs = json.loads(row["preferences"])
            prefs.update(values)
            sql("UPDATE accounts SET preferences=? WHERE id=?", (json.dumps(prefs), row["id"]))
            return {"user": user_view(view_account(sql, request), config)}

    @app.delete("/api/account")
    def remove_account(request: Request, body: PasswordBody):
        with db.tx() as sql:
            row = view_account(sql, request)
        if not row or not check_password(body.password, row["password"]):
            raise HTTPException(401, "The password is incorrect.")
        account_id = row["id"]
        with db.tx(write=True) as sql:
            if not sql("SELECT id FROM accounts WHERE id=? AND password=?",
                       (account_id, row["password"])).fetchone():
                raise HTTPException(409, "The account changed. Try again.")
            for source in sql("SELECT id FROM files WHERE owner=?", (account_id,)).fetchall():
                db.remove_file(sql, source["id"])
            for job in sql("SELECT * FROM jobs WHERE owner=?", (account_id,)).fetchall():
                db.remove_job(sql, job)
            sql("DELETE FROM tokens WHERE account=?", (account_id,))
            sql("DELETE FROM sessions WHERE account=?", (account_id,))
            sql("DELETE FROM accounts WHERE id=?", (account_id,))
        request.state.cookie = ""
        return {"ok": True}
