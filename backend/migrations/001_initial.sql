CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0,
    preferences TEXT NOT NULL DEFAULT '{}', created DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, owner TEXT NOT NULL, account TEXT,
    expires DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
CREATE TABLE IF NOT EXISTS tokens (
    token TEXT PRIMARY KEY, account TEXT NOT NULL, kind TEXT NOT NULL,
    expires DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS token_expiry ON tokens(expires);
CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, size BIGINT NOT NULL,
    format TEXT, state TEXT NOT NULL, error TEXT, lease TEXT,
    created DOUBLE PRECISION NOT NULL, expires DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS file_expiry ON files(expires);
CREATE INDEX IF NOT EXISTS file_queue ON files(state, created);
CREATE INDEX IF NOT EXISTS file_owner ON files(owner, expires);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, tool TEXT NOT NULL, output TEXT NOT NULL,
    settings TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL, error TEXT, lease TEXT,
    attempts INTEGER NOT NULL DEFAULT 0, result TEXT, size BIGINT NOT NULL DEFAULT 0,
    created DOUBLE PRECISION NOT NULL, updated DOUBLE PRECISION NOT NULL, expires DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(status, created);
CREATE INDEX IF NOT EXISTS jobs_expiry ON jobs(expires);
CREATE INDEX IF NOT EXISTS jobs_owner ON jobs(owner, created);
CREATE TABLE IF NOT EXISTS job_files (
    job TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    file TEXT NOT NULL, position INTEGER NOT NULL, PRIMARY KEY (job, position)
);
CREATE INDEX IF NOT EXISTS job_input_lookup ON job_files(file);
CREATE TABLE IF NOT EXISTS workers (
    id TEXT PRIMARY KEY, seen DOUBLE PRECISION NOT NULL, task TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_limits (
    key TEXT PRIMARY KEY, hits INTEGER NOT NULL, expires DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_expiry ON rate_limits(expires);
