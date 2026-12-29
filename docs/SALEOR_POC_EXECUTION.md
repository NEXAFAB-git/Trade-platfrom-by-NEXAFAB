# Saleor POC execution record

## Scope
Branch: `spike/saleor-commerce-poc`
Saleor Core target: `3.23.56`
Python: `3.12`
Data: synthetic test data only
Production access: prohibited
Authentication, authorization, OIDC and invitation acceptance: deferred to a separate PR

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

## Not implemented or verified
- Authentication, OIDC, membership/role resolution, authorization or invitation acceptance.
- Production webhook HTTP endpoint, JWS/RS256 + JWKS verification, asynchronous processing, retries or outbox.
- Live Saleor order creation, negotiated price preservation and supplier-specific fulfillment.
- Automatic remote order reconciliation.
- Full multi-item RFQ/quote service behavior (current workflow test slice is one RFQ item).
- Production deployment or payment operations.

## CI
CI creates a disposable PostgreSQL database, applies every canonical migration using `database/schema/apply.py`, then runs the PostgreSQL-backed POC tests. There is no POC-specific IMPEX SQL script or second migration runner.
