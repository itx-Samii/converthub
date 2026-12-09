# ConvertHub architecture

ConvertHub serves static frontend modules and metadata-rich HTML shells from a same-origin FastAPI service. Caddy provides the production ingress and TLS configuration. No uploaded or generated file is placed in the public asset directory.

## Conversion lifecycle

1. The API streams an upload from the multipart spool to a private randomized path and records a pending inspection.
2. A worker leases the inspection, stages the file, checks the actual content in an isolated subprocess, and records the detected format. The API returns the supported targets for that input.
3. The API validates selected tools, settings, ownership, and queue capacity before recording a job.
4. The worker leases a queued job, stages its inputs, executes the adapter, and publishes its validated result. The UI polls the job endpoint for genuine queued, running, and terminal states.
5. The API serves attachment downloads after checking ownership and expiration. ZIP bundles stream from a bounded temporary archive. Deleting a source removes jobs and results derived from it.
6. The worker expires old source files, results, sessions, email tokens, and local rate counters. Lease recovery marks interrupted jobs as failed so they can be retried.

## Storage and coordination

SQLite and a private local directory support development. Compose uses PostgreSQL for queue, settings, and account state and a shared private volume for file bytes. Redis holds production rate counters. SQL migrations run before each service enters its normal loop. PostgreSQL advisory transaction locks and SQLite write transactions serialize short state transitions. Conversion and format inspection run outside those transactions.

Job settings are encrypted using the installation key stored alongside private job data. Guest and account sessions use opaque cookies whose hashes are stored in the database. Accounts can own previously uploaded guest files after sign-in. An administrator needs both a verified address and a matching deployment configuration.

## Scaling boundaries

API and worker processes are separate. Multiple worker containers may claim from the shared queue. Each worker executes one inspection or conversion at a time and kills timed-out process groups. The default worker consumes both standard and intensive jobs. The optional split-worker profile reserves capacity per queue. The deployment uses one shared storage volume. It does not include resumable uploads or regionally distributed storage.
