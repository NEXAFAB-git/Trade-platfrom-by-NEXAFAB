# Commerce Foundation Proof of Concept

Status: Mercur-first disposable spike. No production engine has been selected or installed.

## Objective

Prove whether Mercur materially reduces IMPEX's multi-supplier marketplace work while leaving buyer organizations, RFQs/quotes, Trade Intelligence, Landed Cost, and shipment intelligence in clean IMPEX-owned modules.

Detailed evidence: [COMMERCE_ENGINE_FINDINGS.md](./COMMERCE_ENGINE_FINDINGS.md) and [MERCUR_FIT_ASSESSMENT.md](./MERCUR_FIT_ASSESSMENT.md).

## Candidate priority

### 1. Mercur + compatible Medusa v2 (first spike)
- MIT-licensed Mercur core with vendor onboarding, seller teams, shared master catalog, seller-specific offers, commissions, order groups, and payout foundations.
- Reviewed Mercur core v2.5.1 pins Medusa to >=2.22.3 <2.24.0 (workspace resolves 2.23.2).
- Runtime guidance: Node.js 24.22.1+ or 22.23.4+, Bun 1.3+, PostgreSQL 14+, Redis for shared multi-instance caching.
- Seller account has one settlement currency; test whether this fits IMPEX suppliers.
- The basic Mercur template does not register a permission resolver. Without a resolver, its permission middleware grants all permissions. IMPEX must register a real fail-closed resolver before testing or exposing role-sensitive vendor routes.
- Some advanced capabilities are Enterprise-licensed; keep the POC on open-source packages only unless explicitly approved.

### 2. Medusa official B2B Starter (reference only)
- Current official starter has buyer companies, employees, spending limits, approvals, and quote workflows.
- Reviewed starter uses Medusa 2.25.5, which is outside Mercur 2.5.1's peer dependency range.
- Source review identified company/employee routes requiring security hardening.
- Use as a design reference or port selected modules only after resolving version compatibility and passing adversarial tests.
- Do not use the deprecated archived `medusajs/b2b-starter-medusa` repository.

### 3. Saleor (fallback)
- BSD-3-Clause commerce core and dashboard.
- Its official marketplace recipe leaves vendor identity, vendor portal, and vendor authorization to the application layer.
- Reconsider only if Mercur's currency, security, or maintenance constraints fail the POC.

## POC scope

Build in a disposable branch/environment with synthetic data only. Do not use production/customer data.

### Slice A — Mercur runtime and compatibility
1. Scaffold using the official Mercur CLI/template.
2. Pin the compatible Mercur/Medusa versions.
3. Run migrations and seed the development environment.
4. Verify backend, operator dashboard, and vendor dashboard start.
5. Record Node, Bun, PostgreSQL, Redis, and memory requirements.
6. Build and run the upstream integration tests relevant to seller, offer, order, and permissions.

### Slice B — vendor identity and security
1. Create Supplier X and Supplier Y.
2. Create two members per supplier with distinct roles.
3. Register a server-side permission resolver that fails closed.
4. Verify every vendor route is scoped to the active seller and the caller's role.
5. Attempt cross-seller reads/writes/deletes by changing IDs.
6. Remove a member and verify access is revoked on the next request.
7. Suspend a seller and verify normal operations are blocked.

### Slice C — supplier catalog and offers
1. Create one master product.
2. Create one offer from Supplier X and one offer from Supplier Y for that product.
3. Give each offer its own SKU, explicit unit of measure, price basis (for example per kg or per piece), MOQ, packaging, origin/manufacturing evidence, stock, and lead time.
4. Test quantity tiers and more than one price currency.
5. Verify each supplier can manage only its own offer and inventory.
6. Verify buyers see approved offers and can compare normalized supplier prices without seeing private supplier data.

### Slice D — buyer business and RFQ
1. Implement BuyerBusiness and BuyerMembership as an IMPEX-owned module.
2. Create Buyer A with two users (admin and buyer).
3. Create Buyer B with a separate membership.
4. Implement RFQ, RFQ items, supplier invitations, supplier quotes, quote messages, and validity.
5. Send one RFQ to both suppliers.
6. Verify each supplier can see only its invitation and its own quote.
7. Verify Buyer A can compare quotes but Buyer B cannot read them.
8. Accept one quote and create an immutable accepted-quote/order snapshot.

### Slice E — checkout, orders, and payouts
1. Complete a cart containing offers from both suppliers.
2. Verify the resulting order group and one order per supplier.
3. Verify each supplier sees only its own order.
4. Verify buyer sees the order group and relevant seller-specific order data.
5. Verify commission arithmetic with decimal-safe calculations.
6. Test payout account onboarding, payout workflow triggers, refunds/reversals, and settlement currency.
7. Record any Enterprise-only dependency or provider-specific limitation.

### Slice F — IMPEX module boundaries
1. Confirm Trade Intelligence can be a separate module/service with documented APIs/events.
2. Confirm Landed Cost can run as a deterministic calculation module without opaque checkout hooks.
3. Confirm external Shipment Intelligence is separate from Medusa fulfillment/order status.
4. Confirm custom IMPEX code can be maintained without forking Mercur core.

## Security acceptance

Use [AUTHORIZATION_TEST_MATRIX.md](./AUTHORIZATION_TEST_MATRIX.md) and add Mercur-specific cases for:
- Missing permission resolver fails closed.
- Seller role separation (admin, inventory, order, accounting, support).
- Cross-seller ID substitution for products, offers, orders, payouts, and members.
- Buyer-business isolation for RFQs, quotes, messages, orders, and documents.
- Revoked membership and suspended seller access.
- Webhook and background-job tenant context.

## Evaluation scorecard

Score each criterion from 1 (poor) to 5 (excellent), recording evidence and engineering time:
- Runtime installation and upgrade complexity
- Seller accounts and membership
- Supplier offer/catalog fit
- Buyer company membership fit
- RFQ/quote workflow effort
- Multi-currency and unit normalization
- Vendor role enforcement and tenant isolation
- Multi-seller order splitting
- Commission and payout provider fit
- API/webhook/event integration
- Deployment and resource footprint
- License and Enterprise-feature exposure
- Actual development time saved versus custom implementation

## Decision gates

- **Pass:** all required workflows work, negative authorization tests pass, and no essential feature depends on unapproved Enterprise packages.
- **Conditional:** Mercur handles seller/catalog/order workflows but buyer accounts, RFQs, currency, or payout behavior need custom modules with a manageable maintenance burden.
- **Reject:** tenant isolation cannot be proven, currency/payout constraints are unacceptable, or customizations require a long-lived core fork.

## Explicit exclusions

- Do not build Trade Intelligence inside Mercur.
- Do not put landed-cost calculations into opaque checkout hooks without an independently testable calculation service.
- Do not use commerce order status as the source of truth for external shipment tracking.
- Do not copy upstream code into IMPEX during evaluation.
- Do not select the production stack until the POC results and dependency/license review are documented.
