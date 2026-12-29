# Saleor POC execution record

## Scope
- Branch: `spike/saleor-commerce-poc`
- Target: Saleor Core `3.23.56`, pinned by image digest in GitHub Actions
- Python: `3.12`
- Test data: synthetic only
- Production access and credentials: prohibited
- Authentication, authorization, OIDC and invitation acceptance: deferred to a separate PR

## Canonical database alignment
The IMPEX database uses only `database/schema/apply.py` and the ordered migrations in `database/schema/migrations/`. This PR adds `0004_saleor_trade_workflows.sql` to that canonical migration chain because the existing migrations did not yet define Product, SupplierListing, OfferPrice, RFQ, RFQItem, RFQInvitation, SupplierQuote, SupplierQuoteItem, TradeOrderGroup, TradeOrder or Saleor webhook event intake.

The migration reuses the existing canonical `impex_buyer_business` table as the physical Business entity for both buyers and suppliers; it does not create a parallel supplier-business table. The physical table name is legacy; the logical domain model calls this entity Business. Existing `impex_user` and `impex_buyer_membership` tables are not duplicated or altered in this PR.

Main and spike IMPEX environments must apply the exact same ordered canonical migrations. The disposable Saleor database remains separately owned and migrated by Saleor. No direct Saleor database access is permitted.

## Implemented
- Python Saleor GraphQL adapter and draft-order mutation builder with negotiated line price and stable external reference.
- PostgreSQL-backed supplier listing/offer-price, RFQ/invitation, quote and acceptance workflows.
- Buyer/supplier business references use the same canonical Business table.
- RFQ row locking and database uniqueness constraints protect quote award.
- Accepted commercial snapshot is protected by a database trigger.
- Saleor draft-order operation mapping and at-most-once retry barrier; ambiguous remote outcomes require manual reconciliation.
- Webhook payload parsing and durable byte-identical raw-body deduplication.

## Validated in isolated CI
- Canonical migration runner applies the full ordered schema to two disposable PostgreSQL databases; checksums, idempotency and resulting schema parity pass.
- PostgreSQL-backed workflow and adapter tests pass.
- Live Saleor Core `3.23.56` integration passes against the exact pinned image and disposable Saleor PostgreSQL/Valkey services.
- Live test verifies negotiated draft-order line price and `isPriceOverridden`.
- Live test creates a fully charged dummy transaction record only in the disposable Saleor CI database, because Saleor requires a paid order before completion. It then completes the draft order and verifies fulfillment from the selected warehouse. This is not a real payment, payment gateway integration or money movement.

## Not implemented — explicit follow-up scope
- Authentication, OIDC, membership/role resolution, authorization or invitation acceptance.
- Production webhook HTTP endpoint, JWS/RS256 + JWKS verification, durable asynchronous processing, retry policy or outbox.
- Full multi-item RFQ/quote service behavior (the current service test slice is one RFQ item while schema supports multiple).
- Automated reconciliation of ambiguous remote order-create outcomes.
- Production deployment, production credentials or payment operations.

## CI evidence
At commit `691e5e427698c0168b0ff239a1a182896a8df88e`, the push and pull-request runs both completed successfully:
- IMPEX Database Schema CI: run `52480743443` — success.
- Saleor POC Tests, pull_request: run `52480743503` — both live Saleor and PostgreSQL jobs succeeded.
- Saleor POC Tests, push: run `52480734285` — both live Saleor and PostgreSQL jobs succeeded.

Documentation updates after that commit will trigger the relevant PR CI again.

## Merge boundary
This POC merge contributes canonical marketplace workflow persistence and a tested, isolated Saleor adapter. It does not authorize production buyer/supplier traffic or imply that identity, production webhook delivery, automated reconciliation, payments or deployment are complete.
