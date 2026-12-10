# Deploy ConvertHub

## Run locally with Compose

Run Docker Engine with Docker Compose v2 on a supported Linux host. The worker sandbox requires Landlock ABI 4 or later on x86-64 or ARM64. Docker Desktop hosts also need a Linux VM that exposes those kernel capabilities. Reserve disk for the Python images, conversion engine packages, and temporary file storage.

```sh
docker compose up --build
```

Open [ConvertHub on localhost](http://localhost:8080). The proxy binds to loopback by default. Copy `.env.example` to `.env` to customize the local installation. The application expects requests to match the configured public origin.

## Services

| Service | Purpose | Storage and network |
| --- | --- | --- |
| Caddy | Static assets, body limits, HTTPS, and API proxy | Publishes HTTP/HTTPS, persists certificate and configuration state |
| FastAPI | Catalog, sessions, uploads, status, metadata, and downloads | Private file volume, internal database network, proxy network |
| Worker | File inspection, engine execution, and expiry cleanup | Private file volume, limited scratch space, internal database network |
| PostgreSQL | Durable job queue, sessions, and account metadata | Private volume, non-superuser application role |
| Redis | Rate-limit state | Internal database network, ephemeral and bounded memory |

API startup applies tracked SQL migrations. PostgreSQL provisions the application role during initialization of an empty data volume. Redis holds disposable rate-limit keys. The worker uses a read-only container filesystem and a restricted child process. A worker health check queries a fresh heartbeat. API health can respond with a degraded status while the worker starts.

## Configure HTTPS

Set these values in the server's protected `.env` before starting a public instance.

| Variable | Production value |
| --- | --- |
| `CONVERTHUB_CADDY_SITE` | The real hostname assigned to this installation, with DNS pointing to the host |
| `CONVERTHUB_PUBLIC_ORIGIN` | The corresponding HTTPS origin, including any nonstandard port |
| `CONVERTHUB_BIND_ADDRESS`, `CONVERTHUB_HTTP_PORT`, `CONVERTHUB_HTTPS_PORT` | The approved bind address and ports 80 and 443 for Caddy-managed public certificates |
| `CONVERTHUB_COOKIE_SECURE` | `true` |
| `CONVERTHUB_DB_PASSWORD`, `CONVERTHUB_DB_OWNER_PASSWORD` | Independent values generated with `openssl rand -hex 32` |
| `CONVERTHUB_REQUIRE_SANDBOX` | `true` for uploaded public files |
| `CONVERTHUB_ADMIN_EMAIL` | An operator-controlled account address |
| `CONVERTHUB_SMTP_HOST`, `PORT`, `FROM`, `USERNAME`, `PASSWORD`, `MODE` | Set the corresponding `CONVERTHUB_SMTP_*` variables for a trusted SMTP server. Prefer authenticated submission with STARTTLS or TLS. |

Restrict `.env` to the service operator. Passwords provisioned at database initialization require a PostgreSQL role password change before updating an existing deployment's Compose environment. Use a trusted ingress that preserves the expected public origin. Keep the API reachable only through the configured proxy and private service networks.

Caddy manages public certificates when it can reach the certificate authority and public challenges can reach the configured hostname. Keep its state volume between releases. Secure cookies require HTTPS.

## Limits and operations

Adjust `CONVERTHUB_MAX_UPLOAD_BYTES` with the corresponding Caddy `CONVERTHUB_PROXY_UPLOAD_LIMIT`, allowing space for multipart fields and headers. The application defaults to 50 MiB per file and an hour of retention. `CONVERTHUB_MAX_QUEUE` controls queue backpressure. `CONVERTHUB_ENGINE_TIMEOUT`, `CONVERTHUB_WORKER_MEMORY`, and `CONVERTHUB_WORKER_CPUS` limit worker resource usage. API scratch space is capped at 256 MiB. Worker scratch uses a separate 384 MiB mount and the worker root filesystem remains read-only. Size that limit for conversion inputs, outputs, and any intermediate files before adjusting upload limits.

Use the default worker to process both queues. To reserve a worker per queue, set `CONVERTHUB_WORKER_QUEUE=standard` in `.env` and run:

```sh
docker compose --profile split-workers up --build -d --wait
```

The standard worker inspects uploads and handles usual conversions. The additional worker processes intensive jobs. Always keep at least one standard or all-queues worker active.

Use `docker compose ps` and `docker compose logs --tail=100 api worker` during diagnosis. Check `/api/health` through the proxy and verify that it returns `status: ok` with a positive worker count. Keep the worker active for automatic expiration. Monitor the conversion volume and keep it outside routine database backups to avoid extending retention of private uploads. Record and test recovery of PostgreSQL metadata and the Caddy state with your deployment's backup policy.

For malware scanning, extend the worker image with `clamscan` and mount updated ClamAV signatures at `/var/lib/clamav`. Set `CONVERTHUB_SCAN_UPLOADS=true` only after confirming the target sandbox can read the signatures and rejects files when scanning fails.

For an upgrade, retain the prior image references and a database backup, build the new images, and run `docker compose up -d --wait`. After health checks, upload a synthetic file and validate the downloaded result. If schema changes prevent rolling back just the images, restore the previous database backup in a maintenance window. Use `docker compose down` to stop services and preserve named volumes.

Set `CONVERTHUB_LIBREOFFICE=1` to enable layout-aware Office exports, including DOC, XLS, and PPT input. In the isolated Compose worker, a styled DOCX preserved its page break and text. Keep the worker scratch mount and Landlock configuration in place. See [TESTING.md](TESTING.md) for the layout smoke command.

The image includes Calibre and libarchive for DRM-free Kindle books and bounded archive reads. HEIC and HEIF use the pillow-heif wheel. See the verification report for specific exercised routes.

## CI and releases

[The verification workflow](.github/workflows/verify.yml) runs Python engine and API tests, audits Python dependencies, builds and starts the Compose stack, and exercises the proxy with a browser test. It uploads synthetic responsive screenshots. Production rollout requires an environment with an approved hostname, configuration, and operator credentials.

Before publishing an image, pin reviewed base image digests, capture the resulting package inventory, and scan the exact image. Review the licenses for installed packages and preserve corresponding notices and sources where the applicable licenses require them. Debian binary license notices are installed under `/usr/share/doc`.

- FFmpeg is available under LGPL terms, with GPL applying to builds that include optional GPL components. Inspect the deployed build with `ffmpeg -buildconf` and review relevant codec patent considerations. [FFmpeg license notes](https://ffmpeg.org/legal.html)
- LibreOffice is available under MPL 2.0 and includes components with their own terms. [LibreOffice licenses](https://www.libreoffice.org/licenses/)
- Tesseract uses Apache 2.0. Review each bundled language model and font's accompanying notice. [Tesseract license](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE)
- Redis 8 is offered under AGPLv3, RSALv2, and SSPLv1. The Compose stack uses Redis 8, which provides the AGPLv3 option. [Redis licenses](https://redis.io/legal/licenses/)

## Public launch checklist

- Point the domain's A record at the approved server. Add an AAAA record only when IPv6 reaches the same ingress. Open ports 80 and 443 at the firewall for Caddy.
- Set the domain and exact HTTPS origin in the deployment environment. Use secure cookies and unique database credentials. Keep PostgreSQL, Redis, and the API private.
- Persist PostgreSQL and Caddy state. Decide whether to self-host PostgreSQL with Compose or connect the API and worker to a managed PostgreSQL instance. For managed PostgreSQL, set `CONVERTHUB_DATABASE_URL` to a TLS-protected connection string for a dedicated runtime role. Compose passes it to the API and both worker profiles. Supply a Compose override if the bundled PostgreSQL service should be disabled.
- Take an encrypted database backup and restore it to a separate database before rollout. Keep uploads outside long-term backups unless the retention policy explicitly covers them.
- Verify the actual domain's public TLS certificate, HTTP-to-HTTPS redirect, secure cookies, and a real upload/download. Confirm SMTP verification and password reset with an operator-controlled inbox before announcing account availability.
- Run the Playwright release flows against the published origin after DNS and TLS are active. Keep prior image references and the database backup available for rollback.

```sh
CONVERTHUB_URL=https://your-domain.example node tests/browser/release-flows.cjs
```
