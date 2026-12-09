from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import os
import secrets
import sqlite3
import time

from cryptography.fernet import Fernet


def new_id():
    return secrets.token_hex(16)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Database:
    def __init__(self, config):
        self.config = config
        self.postgres = bool(config.database_url)
        config.prepare()
        self.sqlite = config.storage / "state.sqlite3"
        self.key = self._load_key()
        self.redis = None
        if config.redis_url:
            import redis
            self.redis = redis.Redis.from_url(config.redis_url, socket_timeout=2)
        self.migrate()

    def _load_key(self):
        path = self.config.storage / ".job-key"
        if not path.exists():
            candidate = path.with_name(f".job-key-{new_id()}")
            with os.fdopen(
                os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
            ) as stream:
                stream.write(Fernet.generate_key())
            try:
                os.link(candidate, path)
            except FileExistsError:
                pass
            finally:
                candidate.unlink()
        return Fernet(path.read_bytes())

    def encrypt_settings(self, settings):
        return self.key.encrypt(json.dumps(settings).encode()).decode()

    def decrypt_settings(self, settings):
        return json.loads(self.key.decrypt(settings.encode()))

    def _connect(self):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row
            return psycopg.connect(self.config.database_url, row_factory=dict_row, connect_timeout=4)
        conn = sqlite3.connect(self.sqlite, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def migrate(self):
        with self.tx(write=True) as sql:
            sql("CREATE TABLE IF NOT EXISTS schema_versions (version TEXT PRIMARY KEY)")
            root = Path(__file__).with_name("migrations")
            for migration in sorted(root.glob("*.sql")):
                if sql("SELECT version FROM schema_versions WHERE version=?", (migration.name,)).fetchone():
                    continue
                for statement in migration.read_text().split(";"):
                    if statement.strip():
                        sql(statement)
                sql("INSERT INTO schema_versions VALUES (?)", (migration.name,))
        if not self.postgres:
            with self.tx() as sql:
                sql("PRAGMA journal_mode=WAL")
            self.sqlite.chmod(0o600)

    @contextmanager
    def tx(self, write=False):
        conn = self._connect()
        try:
            if write:
                if self.postgres:
                    conn.execute("SELECT pg_advisory_xact_lock(452190736)")
                else:
                    conn.execute("BEGIN IMMEDIATE")
            def execute(query, args=()):
                return conn.execute(query.replace("?", "%s") if self.postgres else query, args)
            yield execute
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def limits(self, sql):
        defaults = {
            "upload_bytes": self.config.max_upload_bytes,
            "retention_seconds": self.config.retention_seconds,
            "rate_limit": 90,
            "disabled_tools": [],
        }
        defaults.update({row["key"]: json.loads(row["value"]) for row in sql("SELECT * FROM settings")})
        return defaults

    def mark_rate(self, key, maximum, window=60):
        now = int(time.time())
        bucket = now // window
        key = f"converthub:{bucket}:{digest(key)}"
        if self.redis is not None:
            count, _ = self.redis.pipeline().incr(key).expire(key, window * 2).execute()
            return count <= maximum
        with self.tx(write=True) as sql:
            row = sql("""INSERT INTO rate_limits (key,hits,expires) VALUES (?,1,?)
                ON CONFLICT (key) DO UPDATE SET hits=rate_limits.hits+1 RETURNING hits""",
                (key, (bucket + 1) * window)).fetchone()
            return row["hits"] <= maximum

    def remove_file(self, sql, file_id):
        self.config.assets.joinpath(file_id).unlink(missing_ok=True)
        for job in sql("SELECT j.* FROM jobs j JOIN job_files f ON j.id=f.job WHERE f.file=?", (file_id,)):
            self.remove_job(sql, job)
        sql("DELETE FROM files WHERE id=?", (file_id,))

    def remove_job(self, sql, job):
        if job["result"]:
            self.config.results.joinpath(job["result"]).unlink(missing_ok=True)
        sql("DELETE FROM jobs WHERE id=?", (job["id"],))

    def cleanup(self, sql, now):
        for row in sql("SELECT id FROM files WHERE expires<=?", (now,)).fetchall():
            self.remove_file(sql, row["id"])
        for row in sql("SELECT * FROM jobs WHERE expires<=?", (now,)).fetchall():
            self.remove_job(sql, row)
        for table in ("tokens", "sessions", "rate_limits"):
            sql(f"DELETE FROM {table} WHERE expires<=?", (now,))
        sql("DELETE FROM workers WHERE seen<?", (now - 60,))

    def cleanup_orphans(self, sql, now):
        for directory, table, key in ((self.config.assets, "files", "id"),
                                      (self.config.results, "jobs", "result")):
            retained = {row[key] for row in sql(f"SELECT {key} FROM {table}")}
            for path in directory.iterdir():
                try:
                    if path.name not in retained and path.lstat().st_mtime < now - 600:
                        path.unlink()
                except FileNotFoundError:
                    continue
