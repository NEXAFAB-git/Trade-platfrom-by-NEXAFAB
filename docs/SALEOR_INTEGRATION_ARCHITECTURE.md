# Saleor Integration Architecture for IMPEX

Status: Architecture proposal for an isolated proof of concept. Saleor has not been installed or connected to production.

## Recommendation
Use Saleor as a dedicated commerce engine and keep IMPEX's trade-specific business platform in a separate Python application. Connect them through Saleor's GraphQL API, Apps and webhooks. Do not fork Saleor Core or share its internal database with IMPEX.

## Target topology
1. Existing TypeScript frontend — unchanged; calls IMPEX APIs and approved Saleor public APIs.
2. IMPEX Python backend — owns identity mapping, business memberships, supplier governance, RFQs, quotes, Trade Intelligence, Landed Cost, Shipment Management, audit and orchestration.
3. Saleor Core — owns commerce-native catalog, checkout, order, warehouse inventory and fulfillment records that pass the POC.
4. Python Saleor App/adapter — receives webhooks and calls GraphQL with server-held App credentials.
5. PostgreSQL — separate IMPEX-owned and Saleor-owned databases.
6. Background processing — durable webhook inbox/outbox, retries and idempotent synchronization.

## Data ownership

### IMPEX database
- Users, business memberships and roles.
- Supplier legal identity, onboarding, verification and suspension.
- Vendor ownership mappings and authorization policy.
- RFQs, invitations, quotes, negotiation and accepted quote snapshots.
- HS-code review, trade records, provenance and saved searches.
- Landed-cost scenarios, rate/source snapshots and calculation versions.
- External shipments, vessel/container references and append-only shipment events.
- IMPEX audit events and buyer-facing order grouping.

### Saleor database
- Published commerce products and variants.
- Channels, checkout and commerce pricing.
- Warehouse inventory and fulfillment.
- Saleor-native orders and order lines created by approved IMPEX workflows.

Keep only external IDs, mappings and required business snapshots in IMPEX. Do not duplicate live Saleor inventory or write directly to Saleor tables.

## Source-level design implications

The inspected Saleor 3.23.56 core models show that products/variants support metadata and external references, warehouses have channel-aware inventory associations, and an order can contain multiple fulfillments. This gives us useful commerce primitives, but multiple fulfillments do not themselves prove supplier isolation or automatic multi-vendor order splitting. The inspected product, warehouse and order models do not provide the full IMPEX vendor ownership model.

Saleor App records have explicit permission assignments and App tokens are hashed at rest by Saleor. Webhook records support a secret and GraphQL subscription query. IMPEX must still store its own App credentials securely, grant least privilege, validate webhook authenticity and make event processing idempotent.

## Supplier marketplace
- IMPEX creates and verifies Supplier X/Y and their memberships.
- A Python adapter maps each supplier to vendor references, Saleor products/variants and warehouses.
- Vendor and operator portals are custom apps, dashboard extensions or separate applications.
- Validate authenticated supplier membership, role and ownership on every operation.
- Metadata/attributes may hold references but are not authorization.
- Channel permissions are visibility aids, not security boundaries.

## RFQ and quote lifecycle
RFQs and supplier quotes remain IMPEX-owned because they include supplier invitations, private quote visibility, negotiation, quantity/unit normalization, validity and delivery terms.

Flow: buyer creates RFQ → IMPEX invites suppliers → suppliers submit private quotes → buyer compares responses → buyer accepts one quote → IMPEX stores immutable accepted-quote snapshot → Python adapter creates/updates the Saleor commerce record → IMPEX reconciles Saleor webhooks.

The POC must verify GraphQL support for creating an order from a negotiated quote and preserving agreed price, currency, tax/shipping treatment and buyer identity. Do not assume retail checkout is sufficient for B2B negotiated orders.

## Multi-supplier order model
Use an IMPEX buyer-facing TradeOrderGroup with one supplier-specific TradeOrder per accepted supplier quote. Compare:
- One Saleor order with vendor-owned lines and vendor-specific fulfillments.
- Separate Saleor orders per supplier under one IMPEX TradeOrderGroup.

Select only after testing checkout, tax/shipping, cancellations, partial fulfillment, returns, seller visibility and reconciliation. Do not assume automatic marketplace order splitting.

## Identity and security
- Evaluate a shared OIDC identity provider; Saleor recommends OIDC for user login.
- Map issuer/subject to the stable IMPEX User ID and Saleor customer identity.
- Saleor App tokens remain server-side.
- Use least-privilege App permissions.
- Validate webhook authenticity, persist event identity/idempotency keys and process asynchronously.
- Enforce membership and object ownership in database queries and service methods.
- Test ID substitution, cross-supplier access, revoked membership and webhook replay.

## Shipment boundary
Saleor fulfillment can represent warehouse picking, packing and dispatch. IMPEX Shipment/ShipmentEvent remain authoritative for external logistics: containers, vessels, routes, carrier events, customs milestones and provenance. Map Saleor order/fulfillment IDs to IMPEX shipment records. The main dashboard shows active shipments only; completed shipments remain in Shipment History.

## Payment boundary
Do not enable escrow, wallets, platform-held funds, live split payments or supplier payouts. Use mock/sandbox bank APIs to test initiation, status and reconciliation. No real buyer/supplier funds pass through IMPEX.

## Proof-of-concept stages
1. Pin a supported stable Saleor 3.x release; do not use the development main branch.
2. Run the official local development stack with synthetic data only.
3. Connect a Python adapter to GraphQL and implement authenticated App operations.
4. Model two suppliers, their memberships, shared product concept, supplier offers and separate warehouses.
5. Implement vendor/operator portal proof-of-concept screens.
6. Implement OIDC identity mapping and revocation tests.
7. Implement RFQ/quote workflows in IMPEX and create a commerce order from an accepted quote.
8. Test multi-supplier orders, partial fulfillment, inventory ownership and webhook reconciliation.
9. Prove Supplier X cannot access Supplier Y's records by changing IDs.
10. Record runtime, deployment, resource, upgrade, license and implementation effort.

## Acceptance gates
- IMPEX-owned backend code is Python; the existing TypeScript frontend is unchanged.
- Saleor and IMPEX use separate databases.
- Main and spike IMPEX databases apply identical canonical SQL migrations.
- No direct writes to Saleor internal tables.
- Cross-business and cross-supplier authorization tests pass.
- Accepted quote terms are preserved exactly.
- Multi-supplier order behavior is demonstrated, not assumed.
- Webhook retries and duplicate deliveries are safe.
- Trade Intelligence, Landed Cost and external shipment tracking remain IMPEX domains.
- No real funds are held or transferred by IMPEX.
- No production deployment occurs without explicit approval.
