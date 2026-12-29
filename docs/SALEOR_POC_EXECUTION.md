# Saleor POC execution record

## Scope
Branch: `spike/saleor-commerce-poc`
Saleor Core target: `3.23.56`
Python: `3.12`
Data: synthetic only
Production access: prohibited
Authentication and invitations: explicitly deferred to a later PR

## Chosen first order hypothesis
Use one IMPEX TradeOrderGroup for the buyer-facing transaction and one Saleor draft order per accepted supplier quote. Each supplier order maps to exactly one supplier business and one supplier warehouse. This is an initial hypothesis, not a final architecture decision. It avoids relying on an unproven automatic multi-vendor split in Saleor.

## Implemented in this branch
- POC-only SQL schema at `poc/saleor/schema/0001_saleor_commerce_poc.sql` for product references, supplier offers, RFQs, targeted suppliers, supplier quotes, immutable accepted quote snapshots, supplier-specific Saleor order mappings and webhook idempotency. It is deliberately separate from the canonical IMPEX migration chain.
- Python domain workflow functions.
- Server-side Saleor GraphQL client for draft order creation, passing the negotiated unit price using Saleor's `OrderLineCreateInput.price`.
- Legacy HMAC verification helper clearly marked deprecated-mode only.
- PostgreSQL integration tests and GraphQL client tests.
- Live read-only Saleor connectivity smoke test.

## Still requires a running Saleor instance
- Validate draft order creation against actual 3.23.56 GraphQL schema and App permissions.
- Complete draft order to an order and verify line prices.
- Create two supplier-specific warehouses and stock records.
- Verify fulfillment creation for each supplier-specific order/warehouse.
- Configure async ORDER_CREATED and FULFILLMENT_CREATED webhooks and verify JWS signatures with Saleor JWKS.
- Measure retries, duplicate delivery handling, and reconciliation after transient database/API failure.
- Test order cancellation, partial fulfillment, inventory reservation/release, tax/shipping, multi-currency and returns.

## Important limitations
The experimental POC schema is applied only to its disposable database after the canonical three migrations; it must not be promoted into the canonical schema without a separate review.

The POC does not yet implement a production HTTP webhook endpoint, durable queue/outbox, retry worker, OIDC, account authorization, business membership resolution, invitation processing, supplier portal, or payment operations. The explicit supplier ID parameters are test fixtures only and must not be exposed as authenticated API inputs.

## Decision criteria
Pass only if live Saleor tests prove exact quote-price preservation, separate supplier fulfillment, event verification/idempotency, and cross-supplier isolation. This branch is an evaluation artifact; no production release is implied.
