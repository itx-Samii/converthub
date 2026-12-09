from dataclasses import dataclass, field
import os
from pathlib import Path


def env(name, default=None):
    return os.environ.get(f"CONVERTHUB_{name}", default)


def flag(name):
    return str(env(name, "")).lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Config:
    storage: Path = field(default_factory=lambda: Path(env("STORAGE", ".var/converthub")).resolve())
    database_url: str = field(default_factory=lambda: env("DATABASE_URL", ""))
    redis_url: str = field(default_factory=lambda: env("REDIS_URL", ""))
    origin: str = field(default_factory=lambda: env("PUBLIC_ORIGIN", "").rstrip("/"))
    cookie_secure: bool = field(default_factory=lambda: flag("COOKIE_SECURE"))
    trust_proxy: bool = field(default_factory=lambda: flag("TRUST_PROXY"))
    retention_seconds: int = field(default_factory=lambda: int(env("RETENTION_SECONDS", 3600)))
    max_upload_bytes: int = field(default_factory=lambda: int(env("MAX_UPLOAD_BYTES", 50 * 1024 * 1024)))
    max_queue: int = field(default_factory=lambda: int(env("MAX_QUEUE", 100)))
    engine_timeout: int = field(default_factory=lambda: int(env("ENGINE_TIMEOUT", 180)))
    admin_email: str = field(default_factory=lambda: env("ADMIN_EMAIL", "").strip().lower())
    scan_uploads: bool = field(default_factory=lambda: flag("SCAN_UPLOADS"))

    @property
    def assets(self):
        return self.storage / "files"

    @property
    def results(self):
        return self.storage / "results"

    def prepare(self):
        for directory in (self.storage, self.assets, self.results):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
