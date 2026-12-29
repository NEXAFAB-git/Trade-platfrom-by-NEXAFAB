# IMPEX × Saleor adapter POC

This branch is a limited, isolated evaluation of Saleor 3.23.56 from the IMPEX Python backend boundary. It is not production code and is not an end-to-end marketplace workflow.

## Canonical IMPEX database rule

The canonical IMPEX schema and migration history under `database/schema/` remain the only IMPEX schema. This POC:
- Does not create or migrate an IMPEX database.
- Does not add SQL tables, migrations, ORM models or a parallel persistence layer.
- Does not alter the canonical Business, User or BusinessMembership model.
- Does not change `main`.

The local Saleor development stack has its own Saleor-owned PostgreSQL database. It is separate from any IMPEX database and is managed by Saleor's own migrations.

The current canonical IMPEX migrations do not yet define Product, SupplierListing/OfferPrice, RFQ, SupplierQuote or Order/TradeOrderGroup persistence. Accordingly, this branch does not implement or claim to persist those workflows. Before an end-to-end workflow is built, those entities must be aligned with `docs/DOMAIN_MODEL.md` and introduced through separately reviewed, forward-only migrations in `database/schema/migrations/`. The exact same canonical migrations must then be used in main, spike and other IMPEX environments.

## What this POC currently contains

- A Python server-side Saleor GraphQL client outside Saleor Core.
- A draft-order mutation adapter that passes a supplied negotiated unit price and stable external reference. Its unit tests use a mocked GraphQL response; live order creation and price preservation have not yet been verified.
- A read-only live Saleor connectivity smoke test.
- Pure webhook JSON-envelope parsing only. This is not signature verification, durable intake, deduplication or asynchronous processing.
- POC-only currency formatting helpers and unit tests. They are not an approved canonical IMPEX pricing contract.

## What is deliberately not implemented

- IMPEX-owned product, supplier, offer, RFQ, quote, trade-order or webhook persistence.
- Buyer/supplier workflow orchestration or supplier authorization.
- Durable Saleor order-create attempt tracking or reconciliation.
- Production webhook receiver, JWS/JWKS verification, queue/outbox or retry worker.
- Authentication, OIDC, memberships, roles, invitations or user-facing portals.
- Payments, escrow, wallets, payouts or production deployment.

## Prerequisites and tests

- Python 3.12+
- A disposable Saleor 3.23.56 local instance is optional for the read-only live smoke test.

Install and run the local unit tests:

```bash
python -m venv .venv
# activate the environment
pip install -r poc/saleor/requirements.txt
python -m pytest -q poc/saleor/tests
```

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r poc/saleor/requirements.txt
python -m pytest -q poc/saleor/tests
```

## Saleor local runtime

Use Saleor's official local-development platform, not a production deployment:
https://github.com/saleor/saleor-platform
https://docs.saleor.io/setup/docker-compose

The official platform is local-development-only. Use Saleor Core image `ghcr.io/saleor/saleor:3.23.56`; use the matching 3.23 Dashboard line and record its exact resolved image digest during the run. The platform's PostgreSQL service belongs to Saleor only; this POC does not create an IMPEX database.

Set `SALEOR_GRAPHQL_URL` and `SALEOR_APP_TOKEN` only in the local environment. Never commit tokens. Use a dedicated Saleor App and grant only the permissions needed for each operation under test.

## Start and stop Saleor on Windows

From the repository root, initialize the disposable local Saleor sample dataset:

```powershell
.\poc\saleor\start-saleor.ps1 -InitializeSampleData
```

For later starts, omit `-InitializeSampleData`. Stop the stack with:

```powershell
.\poc\saleor\stop-saleor.ps1
```

The helper clones the official Saleor Platform repository into an ignored local folder and overrides the Core API/worker image to 3.23.56. It does not copy Saleor source into IMPEX.

## Read-only live smoke test

After Saleor is running and a channel plus product variants exist:

```bash
python -m poc.saleor.live_smoke
```

This checks GraphQL reachability and queries the channel/product variants. It does not create orders or mutate Saleor data.

## Integration gates

Before any end-to-end commerce workflow is implemented, approve its canonical IMPEX domain model and forward-only migration(s), then use those same migration files in every IMPEX environment. Validate negotiated-price order creation, supplier-specific fulfillment, webhook authenticity/idempotency, authorization and reconciliation against a disposable Saleor instance. This branch alone does not prove those capabilities.
