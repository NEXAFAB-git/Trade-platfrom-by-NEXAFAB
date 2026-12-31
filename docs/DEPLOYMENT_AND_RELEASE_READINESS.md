# IMPEX deployment and release readiness

Status: local runtime preparation only. Production deployment is intentionally disabled. No cloud environment, production credentials, deployment workflow or production database changes are authorized.

## Current repository capabilities

- Django IMPEX API with WSGI/Gunicorn runtime packaging.
- Canonical PostgreSQL schema and forward-only migration runner through migration 0024.
- Authentication, business membership/invitations, verification, product/supplier marketplace, importer/exporter configuration, supplier discovery, RFQs/quotes/revisions, orders, landed cost, tariffs, trade intelligence and shipment tracking backend workflows.
- Business-scoped APIs and PostgreSQL integration tests for the implemented workflows.
- Non-root Docker image, local-only Compose stack, pinned runtime dependencies, health endpoints, request-correlated JSON logs and a separate email-outbox worker.
- Separate Saleor proof of concept; Saleor remains a separate system and database.

The local Docker image has not yet been built on the current workstation because the Docker Desktop Linux engine is unavailable. Compose configuration validation passed. The runtime has not been deployed.

## Runtime and local Compose

The Docker image uses Python 3.12, a pinned requirements.lock, PostgreSQL client utilities, Gunicorn and a non-root UID/GID 10001. The application image uses a read-only root filesystem in Compose, drops Linux capabilities, enables no-new-privileges, and uses a dedicated private-document volume plus a temporary filesystem.

The Compose stack is for local development only:
1. Copy .env.example to .env.
2. Replace local-only DJANGO_SECRET_KEY, POSTGRES_PASSWORD and IMPEX_EMAIL_ENCRYPTION_KEY values. Keep the Fernet key stable while encrypted outbox messages exist.
3. Run docker compose up --build.
4. Compose starts PostgreSQL, applies canonical migrations once, then starts the API and a separate email-outbox worker.
5. Check http://localhost:8000/health/live and http://localhost:8000/health/ready.
6. Stop with docker compose down. Use docker compose down -v only when intentionally deleting the local PostgreSQL and private-document volumes.

The local API and worker deliberately use Django debug mode and console email. Do not reuse the Compose defaults in staging or production. Keep IMPEX PostgreSQL separate from the Saleor database.

## Health and logs

- GET /health/live reports process liveness and does not depend on PostgreSQL.
- GET /health/ready requires PostgreSQL connectivity and a non-empty impex_schema_migrations ledger. It returns the latest applied migration identifier without exposing database credentials or connection details.
- Each HTTP response includes X-Request-ID. A valid caller-provided ID is retained; invalid or missing IDs are replaced with a random identifier.
- JSON request logs include request ID, method, resolved route template, status and duration. Request bodies, query strings and headers are excluded. Gunicorn access logging is disabled to avoid exposing token-bearing query strings.

## Email outbox worker

The worker repeatedly invokes the existing transactional outbox processor, which uses row locks with SKIP LOCKED, encrypted payloads, retry/backoff and terminal failure handling. It handles SIGTERM/SIGINT and restores prior signal handlers on exit. Delivery is at-least-once if a process crashes after SMTP accepts a message but before the outbox row is marked sent; downstream mail delivery cannot be made exactly-once by the worker.

## CI behavior

- .github/workflows/impex-schema-ci.yml validates canonical migrations against isolated PostgreSQL databases, checks schema parity/idempotency, installs the pinned runtime lock, runs backend tests, validates Compose configuration, builds the non-root image and smoke-tests the local Compose stack.
- .github/workflows/saleor-poc.yml tests the separate Saleor proof of concept.
- These workflows validate code and packaging; they do not deploy an application.

## Release gates still outstanding

1. Start Docker Desktop and complete a local image build and Compose smoke test.
2. Run image vulnerability scanning and pin the approved base image by digest.
3. Provision a separate staging environment and validate backups, migrations, monitoring, secret rotation and restore procedures.
4. Define private object storage and retention policies for verification documents; the current Compose volume is local only.
5. Validate production proxy/trusted-forwarder configuration and HTTPS cookie/CSRF settings.
6. Provision Oracle Cloud only after explicit approval, with a least-privilege deployment identity.
7. Deploy to staging first, run smoke tests and require explicit production approval.
8. Back up the IMPEX database before applying forward-only migrations. Do not automatically downgrade production schema during application rollback.
9. Verify image digest, health, logs and database connectivity after deployment. Application rollback and database restore must remain separate, tested procedures.

## Secrets and environments

- Never commit .env, passwords, API tokens, private keys, Saleor App tokens or database credentials.
- Keep development, staging and production credentials and databases separate.
- Use synthetic data for CI. No real payments or production buyer/supplier traffic are authorized by this configuration.
- External data providers remain disabled until the source-specific permission/reuse evidence and explicit enablement are recorded.

## CD activation rule

Do not add a live deploy job until the image build, security scan, target environment, secrets, health checks, migration/backup procedure, object storage and rollback procedure have been implemented and verified. Oracle Cloud provisioning is a later step and is not assumed to exist.
