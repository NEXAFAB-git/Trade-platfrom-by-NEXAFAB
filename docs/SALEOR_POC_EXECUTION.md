# Saleor POC execution record

## Scope
Branch: `spike/saleor-commerce-poc`
Saleor Core target: `3.23.56`
Python: `3.12`
Data: synthetic Saleor data only
IMPEX database: not created or modified by this POC
Production access: prohibited
Authentication, authorization, memberships and invitations: deferred to a separate PR

## Canonical architecture boundary
The canonical IMPEX schema in `database/schema/migrations/` remains the only IMPEX schema and migration history. This POC does not add tables, migrations, a second IMPEX database, ORM models, or a parallel persistence layer. The disposable Saleor development stack uses Saleor's own database, owned and migrated by Saleor.

The current canonical IMPEX migrations do not yet define the product, supplier-offer, RFQ, quote or trade-order entities required for an end-to-end marketplace workflow. This POC therefore does not implement or claim to persist those workflows. They must be designed against the approved IMPEX domain model and introduced through a separately reviewed canonical migration PR before application code depends on them.

## Implemented in this branch
- Python server-side Saleor GraphQL client, outside Saleor Core.
- Draft-order mutation adapter that passes a supplied negotiated unit price and stable external reference to Saleor. Automated tests use a mocked GraphQL response; live order creation and price preservation are not yet verified.
- Read-only live Saleor connectivity smoke test.
- Pure webhook payload parsing only. No database persistence, signature verification, deduplication guarantee, HTTP receiver or asynchronous processing is implemented.
- POC-only currency formatting utilities and tests. These are not yet the canonical IMPEX pricing/domain contract.

## Explicitly not implemented
- IMPEX product, supplier, offer, RFQ, quotation, trade-order or webhook tables.
- Buyer/supplier business persistence or membership resolution.
- RFQ and quote lifecycle orchestration, award locking or immutable accepted-quote persistence.
- Durable Saleor order-create operation tracking or automatic/manual reconciliation workflow.
- Production webhook endpoint, JWS/JWKS verification, durable inbox/outbox, queue or retry worker.
- Authentication, OIDC, authorization, roles, invitations or user-facing portals.
- Production deployment or payment operations.

## Required before an end-to-end commerce workflow
1. Align the logical entities with `docs/DOMAIN_MODEL.md` and the canonical Business/BusinessMembership direction.
2. Review and approve the required physical schema changes as forward-only migrations under `database/schema/migrations/`.
3. Apply the exact same canonical migration files to main, spike and other environments using `database/schema/apply.py`; do not create a POC-only IMPEX schema or migration runner.
4. Implement Python services against those canonical models and enforce business ownership in the service/API layer.
5. Validate Saleor draft-order creation, negotiated pricing, supplier-specific fulfillment and webhook security against a disposable Saleor instance.
6. Add integration tests using a disposable IMPEX database initialized only with the canonical migrations.

## Local Saleor runtime
Use Saleor's official local-development platform, not a production deployment:
https://github.com/saleor/saleor-platform
https://docs.saleor.io/setup/docker-compose

The official platform is local-development-only. Use Saleor Core image `ghcr.io/saleor/saleor:3.23.56`; use the matching 3.23 Dashboard line and record its exact resolved image digest during the run. Its PostgreSQL database belongs exclusively to Saleor and is not an IMPEX database.

Set `SALEOR_GRAPHQL_URL` and `SALEOR_APP_TOKEN` only in the local environment. Never commit tokens. Create a dedicated Saleor App with least-privilege permissions required by each operation under test.

## Start and stop Saleor on Windows
From the repository root, run the following once to initialize Saleor's disposable local sample dataset:

```powershell
.\poc\saleor\start-saleor.ps1 -InitializeSampleData
```

For later starts, omit `-InitializeSampleData`. Stop the stack with:

```powershell
.\poc\saleor\stop-saleor.ps1
```

The helper clones the official Saleor Platform repository into an ignored local folder and overrides the Core API/worker image to 3.23.56. It does not copy Saleor source into IMPEX.

## Live read-only smoke test
After Saleor is running and a channel plus product variants exist:

```bash
python -m poc.saleor.live_smoke
```

This checks GraphQL reachability and queries the channel/product variants. It does not create orders or mutate Saleor data.

## Decision boundary
This branch is a limited adapter/runtime evaluation, not an end-to-end marketplace POC and not a production release. It makes no claim that multi-supplier workflows, quote persistence, supplier isolation, order reconciliation or fulfillment have been proven.
