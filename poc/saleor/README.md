# IMPEX × Saleor commerce POC

This is a bounded integration POC on `spike/saleor-commerce-poc`, not a production-ready commerce deployment. It demonstrates the agreed IMPEX-owned RFQ/quote workflow and a Saleor 3.23.56 order/fulfillment adapter. Production identity, authorization, webhook delivery and operational controls remain separate follow-up work.

## Database alignment

- The canonical IMPEX migration runner and migration directory under `database/schema/` are the only IMPEX schema path.
- This PR adds the missing marketplace workflow entities as a forward-only canonical migration, `0004_saleor_trade_workflows.sql`; it does not create a POC-only schema, database, or migration runner.
- Buyer and supplier records both reference the existing canonical Business entity, physically named `impex_buyer_business` in the current schema. No duplicate supplier-business table is created.
- The existing canonical User and BusinessMembership tables remain untouched. Synthetic supplier IDs in tests are test context only, not authentication or authorization.
- Saleor has its own separate PostgreSQL database and migration lifecycle. IMPEX stores Saleor external IDs/mappings and agreed commercial snapshots; it never reads or writes Saleor's internal database.

## Workflow entities added to the canonical migration chain

The current main migrations did not yet contain marketplace workflow persistence. Migration 0004 adds:
- Product (IMPEX normalized product concept; Saleor remains owner of its commerce catalog/variants).
- SupplierListing and OfferPrice.
- RFQ, RFQItem and RFQInvitation.
- SupplierQuote and SupplierQuoteItem.
- TradeOrderGroup and supplier-specific TradeOrder mapping.
- Saleor webhook event inbox for byte-identical delivery deduplication.

The accepted commercial snapshot has a database trigger preventing it from being rewritten. The migration reuses the existing canonical Business table for both buyer and supplier references rather than introducing another business identity model.

## Implemented and tested POC workflow

- Supplier-owned listings and price statements.
- Buyer RFQ creation and supplier invitations.
- Supplier quote submission and supplier-scoped quote reads at the workflow service layer.
- RFQ row locking and database uniqueness constraints enforce one accepted quote per RFQ.
- Accepted commercial terms are snapshotted and protected against updates.
- Accepted quote maps to a Saleor draft-order mutation with a stable external reference and negotiated line price.
- Durable local order-create attempt tracking blocks blind retries after an ambiguous remote outcome; manual reconciliation is still required.
- Webhook JSON parsing and byte-identical raw-payload deduplication.
- Live Saleor 3.23.56 CI verifies negotiated draft-order price persistence, order completion after a disposable CI-only fully charged transaction record, and fulfillment from the explicitly selected warehouse.

## Run PostgreSQL-backed tests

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
.\\.venv\\Scripts\\Activate.ps1
pip install -r poc/saleor/requirements.txt
$env:DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/impex_poc"
python database/schema/apply.py
python -m pytest -q poc/saleor/tests
```

## Saleor local runtime

Use the official local-development platform:
- https://github.com/saleor/saleor-platform
- https://docs.saleor.io/setup/docker-compose

Use Saleor Core `ghcr.io/saleor/saleor:3.23.56` and a compatible 3.23 Dashboard. The Saleor database belongs exclusively to Saleor. Set `SALEOR_GRAPHQL_URL` and `SALEOR_APP_TOKEN` locally; never commit credentials. The adapter's unit tests use mocked GraphQL responses. The `saleor-3-23-live-integration` GitHub Actions job starts the pinned Saleor Core image with a disposable Saleor PostgreSQL database and Valkey cache. It creates a sample catalog/admin, creates a draft order with a negotiated line price, verifies the persisted order-line price and override flag, creates a clearly labelled dummy transaction only in that disposable CI database to satisfy Saleor's completion precondition, completes the order, and fulfills it from the explicitly selected warehouse. No real payment or money movement occurs.

## Explicitly deferred — not part of this POC merge

- Authentication, OIDC, business membership resolution, roles, authorization and invitation acceptance (separate PR).
- Production webhook HTTP receiver, JWS/RS256 + JWKS signature verification, durable asynchronous queue/outbox, retry policy and operational monitoring. The current module is only a parsing and byte-identical deduplication primitive. Saleor's webhook documentation recommends signature verification and queue-backed processing for resilient asynchronous delivery: https://docs.saleor.io/developer/extending/webhooks/overview and https://docs.saleor.io/developer/extending/webhooks/asynchronous-events.
- Full multi-item RFQ/quote service behavior; the current workflow service exercises one RFQ item while the schema supports multiple items.
- Automated reconciliation of ambiguous remote order-create outcomes.
- Production deployment, production Saleor credentials, payments, escrow, wallets, platform-held funds and supplier payouts.

**Merge boundary:** merging this POC adds canonical schema and isolated integration code only. It does not activate a production Saleor connection or authorize production buyer/supplier traffic.
