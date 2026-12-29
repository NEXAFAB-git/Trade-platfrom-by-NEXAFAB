# IMPEX deployment and release readiness

Status: preparation only. Production deployment is intentionally disabled until an IMPEX application runtime exists and has passed the release gates below.

## Current repository capabilities

This repository currently contains:
- The canonical IMPEX PostgreSQL schema and ordered SQL migration runner.
- The Python Saleor integration proof of concept and its tests.
- Architecture, product scope and implementation documentation.

It does not yet contain a production IMPEX API application, an application Dockerfile, a production Compose stack, or a deployable frontend bundle. The Saleor POC is not the IMPEX application server. Therefore, publishing or deploying a supposed IMPEX application image now would be misleading and unsafe.

## CI behavior

- `.github/workflows/impex-schema-ci.yml` validates canonical migrations against two disposable PostgreSQL databases and checks migration ledger and schema parity.
- `.github/workflows/saleor-poc.yml` runs PostgreSQL-backed POC tests and a pinned Saleor 3.23.56 live integration against disposable services.
- The Saleor POC workflow is configured to run for relevant pushes to both `main` and `spike/saleor-commerce-poc`, as well as relevant pull requests targeting `main`.

These workflows validate schema and POC behavior. They do not deploy an application.

## Required gates before enabling CD

1. Implement the Python IMPEX API application and define its supported runtime entry point.
2. Add automated API, unit, security/authorization and PostgreSQL integration tests.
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
