import argparse
import json
import logging
import os
from pathlib import Path
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

from backend.settings import Config, env as setting, flag
from backend.storage import Database, new_id

LOG = logging.getLogger("converthub.worker")
ROOT = Path(__file__).resolve().parent.parent


class TaskInterrupted(Exception):
    pass


class Worker:
    def __init__(self, config, store=None, queue="all"):
        self.config = config
        self.db = store or Database(config)
        self.id = socket.gethostname()
        self.last_cleanup = 0.0
        self.last_orphan_sweep = time.time()
        self.queue = queue
        self.last_heartbeat = 0.0
        self.prefer_inspection = True

    def heartbeat(self, sql, task=None):
        sql("""INSERT INTO workers VALUES (?,?,?) ON CONFLICT (id)
            DO UPDATE SET seen=excluded.seen,task=excluded.task""",
            (self.id, time.time(), task))
        self.last_heartbeat = time.monotonic()

    def claim(self):
        now = time.time()
        with self.db.tx(write=True) as sql:
            self.heartbeat(sql)
            if now - self.last_cleanup > 15:
                self.db.cleanup(sql, now)
                sql("""UPDATE files SET state='pending',lease=NULL WHERE state='inspecting'
                    AND id NOT IN (SELECT task FROM workers WHERE task IS NOT NULL)""")
                sql("""UPDATE jobs SET status='failed',lease=NULL,error='The processing worker was interrupted.',
                      updated=? WHERE status='running'
                      AND id NOT IN (SELECT task FROM workers WHERE task IS NOT NULL)""", (now,))
                self.last_cleanup = now
            if now - self.last_orphan_sweep > 300:
                self.db.cleanup_orphans(sql, now)
                self.last_orphan_sweep = now
            upload = None
            if self.queue != "intensive":
                upload = sql("SELECT * FROM files WHERE state='pending' AND expires>? ORDER BY created LIMIT 1",
                             (now,)).fetchone()
            filter_queue = "" if self.queue == "all" else " AND queue=?"
            filters = (now,) if self.queue == "all" else (now, self.queue)
            job = sql(f"""SELECT * FROM jobs WHERE status='queued' AND expires>?{filter_queue}
                      ORDER BY created LIMIT 1""", filters).fetchone()
            lease = new_id()
            if upload and (not job or self.prefer_inspection):
                data = dict(upload)
                data["lease"] = lease
                sql("UPDATE files SET state='inspecting',lease=? WHERE id=?", (lease, data["id"]))
                self.heartbeat(sql, data["id"])
                self.prefer_inspection = False
                return "files", data, []
            if job:
                data = dict(job)
                data["lease"] = lease
                sources = list(sql("""SELECT f.* FROM job_files jf JOIN files f ON jf.file=f.id
                    WHERE jf.job=? AND f.expires>? ORDER BY jf.position""", (job["id"], now)))
                sql("UPDATE jobs SET status='running',lease=?,attempts=attempts+1,updated=? WHERE id=?",
                    (lease, now, job["id"]))
                self.heartbeat(sql, data["id"])
                self.prefer_inspection = True
                return "jobs", data, sources
            return None

    def active(self, table, task):
        column, state = ("state", "inspecting") if table == "files" else ("status", "running")
        refresh = time.monotonic() - self.last_heartbeat > 5
        with self.db.tx(write=refresh) as sql:
            if refresh:
                self.heartbeat(sql, task["id"])
            return sql(f"SELECT id FROM {table} WHERE id=? AND lease=? AND expires>? AND {column}=?",
                       (task["id"], task["lease"], time.time(), state)).fetchone() is not None

    def engine(self, work, table, task, payload, stop):
        timeout = min(25, self.config.engine_timeout) if table == "files" else self.config.engine_timeout
        payload.update(timeout=timeout, require_sandbox=flag("REQUIRE_SANDBOX"))
        pythonpath = os.pathsep.join([str(ROOT), *[os.path.abspath(p) for p in
                                                   os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]])
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
               "HOME": str(work), "TMPDIR": str(work),
               "PYTHONPATH": pythonpath, "PYTHONDONTWRITEBYTECODE": "1",
               "OPENBLAS_NUM_THREADS": "1", "OMP_THREAD_LIMIT": "2",
               "CONVERTHUB_LIBREOFFICE": setting("LIBREOFFICE", "")}
        input_path = work / "request.json"
        input_path.write_text(json.dumps(payload))
        clock = time.monotonic()
        with input_path.open("rb") as stdin, (work / "engine.log").open("w+b") as stdout:
            process = subprocess.Popen([sys.executable, "-m", "backend.sandbox"], cwd=work,
                                       env=env, stdin=stdin, stdout=stdout, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
            try:
                while process.poll() is None:
                    if time.monotonic() - clock > timeout:
                        raise ValueError("The processing time limit was reached.")
                    if stop.wait(0.20) or not self.active(table, task):
                        raise TaskInterrupted()
                stdout.seek(0)
                try:
                    answer = json.loads(stdout.read(4096))
                except (ValueError, UnicodeError):
                    raise ValueError("The engine could not process this file.") from None
                if not isinstance(answer, dict) or process.returncode:
                    raise ValueError("The engine could not process this file.")
                if "error" in answer:
                    raise ValueError(answer["error"])
                return answer
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()

    def process(self, table, task, sources, stop):
        key, lease = task["id"], task["lease"]
        with tempfile.TemporaryDirectory(prefix="converthub-engine-") as staging:
            work = Path(staging)
            try:
                if table == "files":
                    shutil.copyfile(self.config.assets / key, work / "input")
                    answer = self.engine(work, table, task, {
                        "action": "inspect", "source": "input", "filename": task["name"],
                        "scan": self.config.scan_uploads,
                    }, stop)
                    with self.db.tx(write=True) as sql:
                        sql("UPDATE files SET state='ready',format=?,lease=NULL WHERE id=? AND lease=?",
                            (answer["format"], key, lease))
                    return
                if not sources:
                    raise ValueError("The source files have expired.")
                inputs = []
                for index, source in enumerate(sources):
                    path = f"input-{index}.{source['format']}"
                    shutil.copyfile(self.config.assets / source["id"], work / path)
                    inputs.append(path)
                target = f"output.{task['output']}"
                answer = self.engine(work, table, task, {
                    "action": "convert", "tool": task["tool"], "sources": inputs,
                    "output": task["output"], "formats": [row["format"] for row in sources],
                    "settings": self.db.decrypt_settings(task["settings"]), "target": target,
                }, stop)
                generated = work / target
                if not answer.get("ok"):
                    raise ValueError("The engine did not produce an output file.")
                filename = f"{key}-{lease}"
                pending = self.config.results / f".{filename}"
                try:
                    fd = os.open(generated, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                    with os.fdopen(fd, "rb") as source, pending.open("xb") as destination:
                        metadata = os.fstat(source.fileno())
                        size = metadata.st_size
                        if not stat.S_ISREG(metadata.st_mode) or not 0 < size <= 128 * 1024 * 1024:
                            raise ValueError("The resulting file is invalid or exceeds the output limit.")
                        shutil.copyfileobj(source, destination, 1024 * 1024)
                    if pending.stat().st_size != size:
                        raise ValueError("The resulting file changed during validation.")
                    with self.db.tx(write=True) as sql:
                        if sql("SELECT id FROM jobs WHERE id=? AND lease=? AND status='running' AND expires>?",
                               (key, lease, time.time())).fetchone():
                            pending.replace(self.config.results / filename)
                            sql("""UPDATE jobs SET status='succeeded',result=?,size=?,updated=?,lease=NULL
                                WHERE id=?""", (filename, size, time.time(), key))
                finally:
                    pending.unlink(missing_ok=True)
            except TaskInterrupted:
                if stop.is_set() and table == "jobs":
                    self.fail(table, task, "The processing worker was interrupted.")
            except (ValueError, OSError) as exc:
                self.fail(table, task, str(exc) if isinstance(exc, ValueError) else "A required file is unavailable.")
            except Exception:
                LOG.exception("Unhandled engine failure")
                self.fail(table, task, "Processing failed unexpectedly.")

    def fail(self, table, task, error):
        with self.db.tx(write=True) as sql:
            if table == "files":
                failed = sql("UPDATE files SET state='invalid',error=?,lease=NULL WHERE id=? AND lease=?",
                             (error, task["id"], task["lease"])).rowcount
                if failed:
                    self.config.assets.joinpath(task["id"]).unlink(missing_ok=True)
            else:
                sql("UPDATE jobs SET status='failed',error=?,updated=?,lease=NULL WHERE id=? AND lease=?",
                    (error, time.time(), task["id"], task["lease"]))

    def serve(self, stop):
        while not stop.is_set():
            try:
                task = self.claim()
                if task:
                    self.process(*task, stop)
                else:
                    stop.wait(0.35)
            except Exception:
                LOG.exception("Worker loop failed")
                stop.wait(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--health", action="store_true")
    parser.add_argument("--queue", choices=("all", "standard", "intensive"),
                        default=setting("WORKER_QUEUE", "all"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    worker = Worker(Config(), queue=args.queue)
    if args.health:
        with worker.db.tx() as sql:
            return 0 if sql("SELECT id FROM workers WHERE id=? AND seen>?",
                            (worker.id, time.time() - 45)).fetchone() else 1
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    worker.serve(stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
