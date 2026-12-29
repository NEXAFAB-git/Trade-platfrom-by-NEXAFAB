# IMPEX × Saleor commerce POC

This is an isolated evaluation on `spike/saleor-commerce-poc`. It is not production code. Authentication, authorization, OIDC, role processing and invitation acceptance remain deferred to a separate PR as agreed.

## Database alignment

- The canonical IMPEX migration runner and migration directory under `database/schema/` are the only IMPEX schema path.
- This PR adds the missing marketplace workflow entities as a forward-only canonical migration, `0004_saleor_trade_workflows.sql`; it does not create a POC-only schema, database, or migration runner.
- Buyer and supplier records both reference the existing canonical Business entity, physically named `impex_buyer_business` in the current schema. No duplicate supplier-business table is created.
- The existing canonical User and BusinessMembership tables remain untouched. Synthetic supplier IDs in tests are only test context, not authentication or authorization.
- Saleor has its own separate PostgreSQL database and migration lifecycle. IMPEX stores only Saleor external IDs/mappings and agreed commercial snapshots; it never reads or writes Saleor's internal database.

## Workflow entities added to the canonical migration chain

The current main migrations did not yet contain marketplace workflow persistence. Migration 0004 adds only those missing domain entities:
- Product (IMPEX normalized product concept; Saleor remains owner of its commerce catalog/variants).
- SupplierListing and OfferPrice (separate supplier-owned listing and price statement).
- RFQ, RFQItem and RFQInvitation.
- SupplierQuote and SupplierQuoteItem.
- TradeOrderGroup and supplier-specific TradeOrder mapping.
- Saleor webhook event inbox for byte-identical delivery deduplication.

The accepted commercial snapshot has a database trigger preventing it from being rewritten. The migration reuses the existing canonical Business table for both buyer and supplier references rather than introducing another business identity model.

## Implemented POC workflow

- Two suppliers can create separate listings and price statements for the same IMPEX Product.
- A buyer can create an RFQ and invite selected suppliers.
- Invited suppliers can submit private quote records; supplier-scoped reads are tested at the workflow query layer.
- The buyer can accept one quote; the RFQ is locked during award and a partial unique index enforces one accepted quote per RFQ.
- Accepted commercial terms are snapshotted and protected against updates.
- The accepted quote maps to a Saleor draft-order mutation with a stable external reference and negotiated line price.
- Durable local order-create attempt tracking blocks blind retries after an ambiguous remote outcome; manual reconciliation is still required.
- Webhook JSON is parsed and byte-identical deliveries are durably deduplicated. Production signature verification (JWS/RS256 + JWKS), HTTP receiver, asynchronous processing and retries are not implemented.

## Run tests

Use a disposable PostgreSQL database only. Apply the exact canonical migration set using the repository runner, then run tests:

```bash
python -m venv .venv
pip install -r poc/saleor/requirements.txt
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/impex_poc
python database/schema/apply.py
python -m pytest -q poc/saleor/tests
```

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r poc/saleor/requirements.txt
$env:DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/impex_poc"
python database/schema/apply.py
python -m pytest -q poc/saleor/tests
```

## Saleor local runtime

Use the official local-development platform:
https://github.com/saleor/saleor-platform
https://docs.saleor.io/setup/docker-compose

Use Saleor Core `ghcr.io/saleor/saleor:3.23.56` and a compatible 3.23 Dashboard. The Saleor database belongs exclusively to Saleor. Set `SALEOR_GRAPHQL_URL` and `SALEOR_APP_TOKEN` locally; never commit credentials. The adapter's unit tests use mocked GraphQL responses. The `saleor-3-23-live-integration` GitHub Actions job separately starts the pinned Saleor Core 3.23.56 image with a disposable Saleor PostgreSQL database and Valkey cache. It creates a sample catalog/admin, creates a draft order with a negotiated line price, verifies the persisted order-line price and override flag, completes the order, and fulfills it from the explicitly selected warehouse. The live tests create no production records and do not use the Saleor database for IMPEX persistence.

## Explicitly deferred

- Authentication, OIDC, business membership resolution, roles, authorization and invitation acceptance (separate PR).
- Production webhook JWS/JWKS verification, receiver, durable queue/outbox and async retries.
- Full multi-item RFQ/quote commercial workflow; current service slice tests a single RFQ item while schema supports multiple items.
- Live Saleor order/fulfillment validation, automated remote reconciliation and production deployment.
- Payments, escrow, wallets, platform-held funds and supplier payouts.
