ALTER TABLE jobs ADD COLUMN queue TEXT NOT NULL DEFAULT 'standard';
CREATE INDEX IF NOT EXISTS jobs_by_queue ON jobs(queue, status, created);
