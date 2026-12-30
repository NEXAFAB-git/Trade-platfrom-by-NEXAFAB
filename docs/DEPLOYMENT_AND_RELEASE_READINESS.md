# IMPEX deployment and release readiness

Status: preparation only. Production deployment is intentionally disabled until an IMPEX application runtime exists and has passed the release gates below.

## Current repository capabilities

This repository currently contains:
- A Django IMPEX API application with a WSGI entry point and business-scoped APIs for identity, company verification, catalog/suppliers, importer sourcing, RFQs/quotes and landed-cost estimates.
- The canonical PostgreSQL schema and ordered migration runner (through migration 0012 on the landed-cost feature branch).
- PostgreSQL-backed integration tests for authentication, memberships, verification, marketplace, importer, RFQ/quote acceptance and landed-cost workflows.
- A separate Python Saleor 3.23.56 integration proof of concept and live GraphQL tests.

The feature branch now includes a non-root Django/Gunicorn Docker image, a local-only Compose stack with a separate PostgreSQL service and one-shot migration service, pinned runtime dependencies, liveness/readiness endpoints and JSON request-correlated logs. The container is built in CI but has not been deployed. There is still no configured production environment or deployable frontend bundle. The Saleor POC is not the IMPEX application server.

## CI behavior

- `.github/workflows/impex-schema-ci.yml` validates canonical migrations against two disposable PostgreSQL databases, checks schema parity, installs the pinned runtime lock, runs PostgreSQL-backed integration tests and builds the non-root API image.
- `.github/workflows/saleor-poc.yml` runs PostgreSQL-backed POC tests and a pinned Saleor 3.23.56 live integration against disposable services.
- The Saleor POC workflow is configured to run for relevant pushes to both `main` and `spike/saleor-commerce-poc`, as well as relevant pull requests targeting `main`.

These workflows validate schema and POC behavior. They do not deploy an application.

## Required gates before enabling CD

1. Package and harden the existing Django IMPEX API for production, including its supported WSGI runtime entry point.
2. Expand automated API, unit, security/authorization and PostgreSQL integration tests to cover every remaining business workflow.
3. Add a production Dockerfile with a non-root runtime, pinned dependencies, health/readiness endpoint and graceful shutdown.
4. Add a local development Compose configuration using disposable/local credentials only. Keep IMPEX PostgreSQL and Saleor PostgreSQL separate.
5. Build and scan an immutable image; publish it to GHCR using the commit SHA as its immutable tag.
6. Provision Oracle Cloud only when approved. Use a dedicated deploy identity with least privilege; do not expose SSH private keys or production credentials in source.
7. Deploy to staging first, run health and smoke tests, and require explicit production approval until production release policy is approved.
8. Back up the IMPEX database before migrations. Apply forward-only migrations as a separately logged release step. Do not automatically downgrade production schema during application rollback.
9. Verify the deployed image digest, application health, logs and database connectivity. If the application health check fails, restore the previous application image; database recovery must follow a tested backup-restore procedure.

## Secrets and environments

- Never commit `.env`, passwords, API tokens, private keys, Saleor App tokens or database credentials.
- Use GitHub Actions environment secrets and a restricted deployment identity only after the target environment exists.
- Keep staging and production credentials and databases separate.
- Use synthetic data for CI and POC workflows. No real payments or production buyer/supplier traffic are authorized by this configuration.

## CD activation rule

Do not add a live deploy job until the application runtime, image build, target environment, secrets, health checks, migration/backup procedure and rollback procedure have all been implemented and verified. Oracle Cloud provisioning is a later step and is not assumed to exist.


## Local container workflow

The Compose stack is for local development only; it deliberately enables Django debug mode and console email:
1. Copy `.env.example` to `.env`.
2. Replace `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` with local-only random values. Generate a valid `IMPEX_EMAIL_ENCRYPTION_KEY` using the command shown in `.env.example`.
3. Run `docker compose up --build`.
4. Compose starts PostgreSQL, runs the forward-only migration command once, then starts the API and a separate email-outbox worker. The local worker uses console email; queued authentication messages are encrypted at rest with the configured Fernet key.
5. Check `http://localhost:8000/health/live` for process liveness and `http://localhost:8000/health/ready` for database/schema readiness.
6. Stop with `docker compose down`. Use `docker compose down -v` only when intentionally deleting the local database and private-document volumes.

The API and email-worker containers run as UID/GID 10001. The API has a read-only root filesystem in Compose, drops Linux capabilities and uses a dedicated private-document volume. The worker polls the transactional email outbox, uses row locks with `SKIP LOCKED`, retries transient delivery failures with exponential backoff and stops after eight attempts; delivery is at-least-once if a process crashes after SMTP accepts a message but before the outbox row is marked sent. Application logs are JSON and include the request ID, HTTP method, resolved route template, status and duration; raw query strings, request headers and bodies are deliberately excluded. Gunicorn access logging is disabled to avoid leaking query-string tokens. Request IDs are returned in `X-Request-ID`; valid caller-supplied IDs are retained, otherwise a random ID is generated. Do not put personal data, credentials or tokens in the request-ID header.

The runtime lock records the exact versions observed in the successful PostgreSQL CI environment plus the pinned WSGI server. The CI image build validates dependency resolution and container assembly. The base image tag is not digest-pinned yet; pin and scan the approved base-image digest before a production release.

## Health endpoints
- `GET /health/live` — confirms the process is responding; no database dependency.
- `GET /health/ready` — requires PostgreSQL connectivity and an applied IMPEX schema ledger; returns the latest applied migration identifier. It does not disclose database hostnames or credentials.
