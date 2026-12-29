# Saleor Commerce Integration Proof of Concept

Status: Approved candidate for isolated evaluation only. No production selection or deployment is authorized.

## Objective
Determine whether Saleor can provide the commerce primitives IMPEX needs while the IMPEX-owned Python backend retains control of supplier governance, buyer businesses, RFQs/quotes, Trade Intelligence, Landed Cost and Shipment Management.

## Environment
- Use the official Saleor local development stack with synthetic data.
- Keep a separate disposable IMPEX PostgreSQL database using canonical SQL migrations.
- Saleor uses its own database and migration lifecycle.
- Do not connect to production or copy customer data.
- Pin Saleor Core 3.23.56 for the initial reproducible POC and use Python 3.12 (Saleor declares >=3.12,<3.13 for this release). Pin the matching supported Dashboard release separately. Recheck the latest stable tag before starting the POC; do not use the development main branch.
- Keep all IMPEX backend experiment code in Python; the existing frontend remains TypeScript.

## Slice A — Runtime and API
1. Start Saleor Core, Dashboard, PostgreSQL, cache and required workers locally.
2. Record exact release versions and supported runtime requirements.
3. Build a Python integration adapter.
4. Authenticate using a server-side Saleor App token.
5. Query products, variants, channels, warehouses and orders.
6. Register a webhook and test authenticity, idempotency and retries.
7. Confirm no App secret reaches the browser.

## Slice B — Supplier and catalog
1. Create Supplier X and Supplier Y in IMPEX.
2. Create multiple members with distinct supplier roles.
3. Map suppliers to Saleor-side vendor references.
4. Create a shared product concept with supplier-specific offers, SKUs, price basis, MOQ, currency, origin and lead time.
5. Represent stock through separate Saleor warehouses where appropriate.
6. Test that each supplier manages only its own product, offer and inventory.
7. Test cross-supplier access by substituting product, variant, warehouse and supplier IDs.

## Slice C — Identity and authorization
1. Evaluate an OIDC provider shared by IMPEX and Saleor.
2. Map issuer/subject to the stable IMPEX User ID and Saleor customer identity.
3. Test login, token expiry, membership revocation and role changes.
4. Confirm channel permissions are used only for visibility.
5. Test buyer-to-buyer and buyer-to-supplier IDOR cases.

## Slice D — RFQ and negotiated quote
1. Implement RFQ, RFQItem, RFQInvitation, SupplierQuote and SupplierQuoteItem in the IMPEX Python service.
2. Invite both suppliers to one RFQ.
3. Prove each supplier sees only its own invitation and quote.
4. Prove the buyer can compare quotes submitted to its RFQ.
5. Accept a quote and store an immutable snapshot of currency, unit, quantity, delivery terms, price and validity.
6. Create a Saleor commerce record from the accepted quote.
7. Verify negotiated terms are preserved.

## Slice E — Multi-supplier orders and fulfillment
Compare one Saleor order with vendor-owned lines/fulfillments against separate supplier orders grouped by one IMPEX TradeOrderGroup.

Test mixed-supplier carts, per-supplier visibility, partial fulfillment, cancellations, inventory reservation/release, taxes, shipping, currencies, returns and webhook reconciliation. Do not select an order model until all cases are demonstrated.

## Slice F — Trade-domain boundaries
- Keep Trade Intelligence and its eight approved filters in IMPEX.
- Keep landed-cost calculations deterministic and versioned in IMPEX.
- Keep container/vessel/carrier tracking and append-only ShipmentEvents in IMPEX.
- Map Saleor order/fulfillment IDs to IMPEX records without treating fulfillment status as external shipment truth.
- Keep active shipments on the main dashboard and completed shipments in Shipment History.

## Payment exclusions
Do not implement escrow, wallets, platform-held funds, live split payments or supplier payouts. Use sandbox/mock bank APIs for initiation, status and reconciliation. Clearly label every sandbox transaction.

## Security acceptance
- Supplier X cannot read or mutate Supplier Y's products, offers, warehouses, stock, orders or fulfillments.
- Buyer A cannot access Buyer B's private RFQs, quotes, orders or documents.
- Missing identity or membership context denies access.
- Channel permissions are not relied on for isolation.
- Webhook authenticity and idempotency are tested.
- App tokens remain server-side.
- Critical operations are auditable without logging secrets or raw tokens.

## Decision gates
- Pass: workflows work, authorization tests pass, quote terms are preserved, custom code stays outside Saleor Core, and licensing/operations are acceptable.
- Conditional: Saleor handles catalog/inventory/orders but marketplace or B2B behavior needs manageable custom Python workflows.
- Reject: tenant isolation cannot be proven, negotiated order creation is unreliable, essential behavior requires a long-lived core fork, or operating/licensing constraints are unacceptable.

A POC pass authorizes a separate architecture review, not automatic production deployment.
