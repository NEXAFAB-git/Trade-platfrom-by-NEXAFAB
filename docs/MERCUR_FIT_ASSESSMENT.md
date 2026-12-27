# Mercur Fit Assessment for IMPEX

Audit date: 2026-12-27
Repository reviewed: https://github.com/mercurjs/mercur
Current reviewed release: `@mercurjs/core` 2.5.1
Status: Strongest marketplace candidate; disposable proof of concept required before production adoption.

## Executive recommendation

**Evaluate Mercur first as the marketplace foundation for IMPEX.** It is a closer match than a generic commerce engine because its core already models independent sellers, shared master products, seller-owned offers, seller teams, per-seller orders, commissions, and payouts.

Do not treat Mercur as the complete IMPEX product. Build IMPEX-specific buyer organizations, RFQs/quotes, Trade Intelligence, Landed Cost, and shipment intelligence as separate modules/workflows around the marketplace core.

This recommendation is provisional until the security, currency, payout, compatibility, and integration proof-of-concept gates below pass.

## Repository and licensing

- Repository: https://github.com/mercurjs/mercur
- The repository is public and not archived.
- Latest reviewed release commit: 2026-12-22, version 2.5.1.
- GitHub Actions for that commit completed successfully for both **Lint** and **Build & Integration Test**. This is upstream CI evidence, not an IMPEX integration test.
- `@mercurjs/core` declares MIT licensing.
- The repository uses an open-core model. The README lists advanced capabilities such as EAN matching/deduplication, Buy Box, master-data governance, multi-channel stock sync, automated split payouts, and vendor KYC under Mercur Enterprise. Do not rely on these without confirming the license and feature boundary.
- No Mercur source has been copied into IMPEX.

## Technology compatibility

The current reviewed `@mercurjs/core` package:
- Version: 2.5.1
- Peer dependencies pin Medusa to `>=2.22.3 <2.24.0`.
- Workspace resolves Medusa 2.23.2.
- Requires Node.js >=22.22.0 in package metadata.
- Current Mercur documentation recommends Node.js 24.22.1+ or 22.23.4+, Bun 1.3+, and PostgreSQL 14+.
- Redis is part of the documented runtime stack; Mercur's `withMercur` can use in-memory caching when Redis is not configured, but multi-instance deployments need a shared Redis cache.

**Compatibility warning:** the current official Medusa B2B starter reviewed separately uses Medusa 2.25.5. It is outside Mercur 2.5.1's declared Medusa peer range. Do not install both packages together or copy its modules without a deliberate port and integration test. The older `medusajs/b2b-starter-medusa` repository is deprecated/archived; use the current `medusajs/b2b-starter` only as a reference.

## Capabilities that map well to IMPEX

### 1. Seller businesses and seller teams
- Seller accounts have onboarding and lifecycle states: pending approval, open, suspended, and terminated.
- Seller members are many-to-many: a person can belong to multiple seller accounts, and each membership has its own role.
- Vendor requests identify the active seller through the authenticated seller context and verify the member belongs to that seller.
- Seller removal/suspension is checked on subsequent requests rather than relying on a long-lived cached membership authorization read.

### 2. Shared catalog and supplier-specific offers
Mercur separates:
- **Master product:** the shared product definition.
- **Offer:** one seller's offer for a master product variant.
- **Offer price:** seller-specific price rows attached to the shared variant price set using the offer ID.
- **Offer inventory:** inventory items linked to the offer, not globally to the master variant.

This directly supports a marketplace where multiple Pakistani or international suppliers can offer the same product while keeping their own SKU, price, stock, shipping profile, and lead time. However, the reviewed Offer model does not provide dedicated fields for all IMPEX commercial details such as price basis (per kg/per piece/per set), unit of measure, MOQ, packaging, manufacturing country, or certification evidence. These should be explicit IMPEX offer fields/relations rather than buried in unvalidated free-form metadata.

### 3. Marketplace governance
- Operator-managed seller approval, suspension, and termination.
- Shared catalog product-change review and moderation workflows.
- Seller-owned offer management.
- Vendor and operator dashboards.

### 4. Multi-seller order processing
- One customer cart can be split into separate orders per seller.
- An order group links the customer's checkout to the seller-specific orders.
- Commission rules can be applied to products, categories, collections, or sellers.
- Order group APIs return only groups belonging to the authenticated customer.
- Vendor order lists and detail routes include seller-specific filters/validation.

### 5. Payout foundation
- Payout account, payout, and payout reversal data models/workflows exist.
- The documented Stripe Connect integration can run scheduled payout workflows.
- Other payout providers require an implementation of the payout provider interface and their own job/subscriber scheduling.
- Confirm the exact open-source versus Enterprise boundary for automated settlement/split payout features before relying on them.

## Gaps IMPEX must implement

| IMPEX requirement | Mercur coverage | Required IMPEX work |
|---|---|---|
| Supplier onboarding and profiles | Strong | Add trade-specific verification fields and evidence |
| Multi-user supplier businesses | Strong | Map supplier business terminology and required roles |
| Same product from multiple suppliers | Strong | Add HS classification review, origin/manufacturing evidence, product specifications |
| Supplier-specific offers/prices/stock | Strong | Add explicit unit-of-measure, price basis, MOQ, packaging, origin/manufacturing evidence, and certifications; validate currencies and quantity tiers |
| Buyer business accounts with multiple buyers | Not established as first-class in reviewed core | Implement BuyerBusiness, BuyerMembership, roles, invitations, and access checks |
| RFQs | No RFQ/quote domain found in reviewed repository tree | Implement RFQ, RFQ items, supplier invitations, supplier quotes, messages, validity, and acceptance |
| Negotiated quote to order | No buyer RFQ flow found | Implement immutable accepted quote/order snapshot and integration with Medusa order workflows |
| Trade Intelligence | Not provided | Custom source adapters, normalized trade records, exact eight approved filters, provenance |
| Landed Cost | Not provided | Custom deterministic calculation service with rate/tariff snapshots |
| Shipment intelligence/tracking | Standard fulfillment is not equivalent to external trade shipment intelligence | Custom shipment records, append-only events, provider adapters, active-only dashboard and separate history |
| Buyer/supplier data isolation | Seller scope is built into vendor context | Implement buyer-company scoping and cross-party RFQ/quote privacy |
| Multi-currency supplier settlement | Seller account has one currency | Validate whether one settlement currency per seller is acceptable; design explicit conversion/settlement rules or extend carefully |
| Supplier KYC/compliance | Some advanced vendor KYC listed as Enterprise | Build a minimal internal review process or evaluate licensed feature separately |

## Security source review

### Positive controls observed
- Vendor API catch-all middleware authenticates the member, resolves the active seller, and checks the member-to-seller relationship.
- Vendor offer list middleware injects the authenticated seller ID as a filter.
- Offer detail read/update/delete handlers call seller-offer ownership validation.
- Vendor order list applies a seller-link filter; order detail validates that the order belongs to the active seller.
- Seller-specific path parameters are checked against the active seller context.
- Mercur's lifecycle documentation warns that pending-approval sellers receive the full Vendor API by design so they can complete setup; role permissions alone do not restrict access by seller status. IMPEX must add a lifecycle gate: onboarding-only permissions while pending, normal role permissions only when open, and no operational permissions when suspended or terminated. The spike resolver prototype now models this rule, but it still requires API-level integration tests.
- The repository includes a static route-permission test that checks authenticated vendor/admin routes declare permission requirements.
- Upstream integration tests explicitly verify that vendor routes allow all permissions when the permissions module is not configured, and enforce restrictions when a test resolver is registered. This confirms the fallback is intentional and must be overridden for IMPEX.

### Critical configuration requirement
Mercur's permission middleware resolves an `IPermissionResolver` from a module named `permissions`. The reviewed `withMercur` basic template does not register a permission resolver. Its `rbac` feature flag is opt-in and must be explicitly enabled when using role-based permissions.

The middleware has two fail-open branches: it grants all permissions when the resolver is absent, and it also grants all permissions when `auth_context.actor_id` is absent—even if a resolver is registered. This second branch means a custom resolver alone cannot guarantee fail-closed behavior.

A supported membership lookup path has now been identified for the POC: Medusa module configuration can inject the main `seller` service into the custom `permissions` module through its `dependencies` property. The resolver can use Mercur's `listSellerMembers` service method with seller-member ID, seller ID, and actor ID filters. This avoids importing Mercur's private model or accessing its tables directly, but it is a version-sensitive dependency that needs integration tests.

Therefore:
- Seller membership isolation and role-based authorization are different controls.
- Enable `featureFlags.rbac: true` explicitly.
- Register the custom `permissions` module and inject `seller` as a dependency.
- Check seller status through the Seller service: pending suppliers receive onboarding-only permissions; suspended, terminated, or unknown statuses receive no operational permissions.
- Derive permissions from a verified server-side membership; never trust a role supplied by the client.
- Maintain a small, version-pinned Mercur patch/fork (or obtain an upstream fix) that denies requests when the resolver or actor ID is missing. The exact patch and regression tests are recorded in `spikes/mercur/permissions/FAIL_CLOSED_PATCH.md`.
- Use an explicit platform-admin actor allowlist; do not give broad admin permissions to every authenticated admin session by default.
- Add functional negative tests for every role and resource. Static route coverage tests alone are insufficient.

### Required security tests
1. Seller X cannot retrieve, modify, or delete Seller Y offers, products, members, orders, payout accounts, or documents by changing IDs.
2. A member removed from Seller X loses access on the next request.
3. A suspended/terminated seller cannot use normal vendor operations.
4. A seller inventory role cannot manage payouts or member administration.
5. A seller accounting role cannot edit product listings unless explicitly granted.
6. A seller admin cannot change membership in another seller account.
7. Buyer A cannot access Buyer B's RFQ, quote, messages, order, or shipment documents.
8. A supplier invited to an RFQ cannot read another invited supplier's quote.
9. Missing permission-resolver configuration must fail closed in IMPEX; it must never silently grant all.
10. Test IDOR, mass assignment, exports, webhooks, and background jobs.

## Important commercial and operational constraints

### Seller currency
The Seller model has a single `currency_code`. The seller documentation says one seller account operates in exactly one currency, including its prices and payouts, and suggests separate seller accounts per currency. Offer price rows themselves support currency codes and quantity tiers, but the seller-account settlement model remains a constraint to test.

For IMPEX, decide whether:
- Each supplier chooses one settlement currency and offer prices can be quoted in buyer-facing currencies; or
- A supplier needs multiple settlement currencies, requiring a custom extension.

Do not create duplicate seller accounts per currency without testing the impact on supplier identity, listings, analytics, and compliance.

### Payouts
The payout module supplies records/workflows, but schedules belong to the provider integration. Stripe Connect is the only payout provider identified as shipping out of the box in the reviewed product description. Non-Stripe providers need a custom adapter and scheduler. Financial settlement features listed under Enterprise require a separate license review.

### Runtime and operations
- Mercur is TypeScript/Node.js and uses Bun.
- Core commerce is Medusa 2.23.x within the declared peer range.
- PostgreSQL is required; Redis is appropriate for multi-instance shared caching and background work.
- This differs from a Python/FastAPI-first backend. Keep any future Python trade-data ingestion worker behind a documented API/event contract rather than forcing it into the Node commerce runtime.

## Recommended architecture if the POC passes

- **Mercur + Medusa:** supplier accounts, shared catalog, offers, vendor panel, commissions, seller-specific orders, operator panel.
- **IMPEX buyer identity module:** buyer businesses, memberships, invitations, and buyer roles.
- **IMPEX RFQ module:** RFQs, supplier invitations, quotes, messages, comparison, acceptance.
- **Trade Intelligence module/service:** exact eight filters, source provenance, import/export and shipment records.
- **Landed Cost module/service:** deterministic, versioned estimates.
- **Shipment Intelligence module/service:** external shipment events and active shipment lifecycle.
- **IMPEX storefront:** custom buyer experience and product/offer comparison; Mercur's default starter does not remove the need to build the IMPEX buyer-facing product experience.

Keep all custom IMPEX code in its own plugin/module layer. Do not fork Mercur core unless a proven blocker leaves no extension point.

## Proof-of-concept acceptance gates

- Install the exact compatible Mercur/Medusa versions and complete a clean build.
- Run a synthetic two-supplier marketplace with multiple offers for one master product.
- Prove vendor isolation and role enforcement with the test matrix.
- Implement one buyer company with two users and a minimal buyer membership model.
- Implement one RFQ sent to two suppliers, with private independent quotes and one accepted quote.
- Create the resulting multi-seller order group and confirm per-seller order ownership.
- Verify currency/quantity normalization and payout behavior.
- Verify custom IMPEX modules can be added without forking the core.
- Record actual time saved, maintenance burden, and any Enterprise-only dependencies.

No production architecture is approved until every gate passes.
