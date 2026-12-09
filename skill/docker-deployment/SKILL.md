---
name: docker-deployment
description: Use when changing ConvertHub Dockerfiles, Compose, database initialization, the reverse proxy, worker isolation, rollout verification, or CI imaging.
---

# Docker Deployment

## Implementation

Use `compose.yaml` and `DEPLOYMENT.md` as the service contract. Keep API and worker engine capabilities aligned. Bind the public proxy separately from the internal queue network and maintain private persistent storage. Scope migrations to a non-superuser app role. Use health checks for API, proxy, database, rate limiter, and worker heartbeat.

## Security

Run parser processes with a non-root UID, bounded memory and CPU, no additional Linux capabilities, and a read-only root filesystem. Review base images and conversion dependencies before redistribution. Generate production credentials outside source control and limit access to Compose environment files and service logs.

## Verification

Run `docker compose --env-file .env.example config --quiet`, build the images, and start a scoped Compose project. Through the proxy, perform a real upload, conversion, validated download, and deletion. Check effective UID, worker network membership, and persistent recovery after restart. Report daemon, registry, or runtime errors with the failing command.
