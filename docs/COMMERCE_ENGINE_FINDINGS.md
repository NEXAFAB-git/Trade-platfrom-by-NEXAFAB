# Commerce Engine Findings — Mercur, Medusa, and Saleor

Audit date: 2026-12-27
Status: Source-level comparison. No third-party code has been copied or deployed.

## Executive decision

**Mercur is now the first candidate for a disposable IMPEX marketplace proof of concept.** It is built on Medusa and already provides multi-vendor seller accounts, seller teams, shared master catalog, seller-specific offers, per-seller order splitting, commissions, and payout foundations.

Medusa's official B2B Starter remains a useful reference for buyer-company accounts and RFQ/quote workflows, but its current version is Medusa 2.25.5 while Mercur 2.5.1 pins Medusa to >=2.22.3 <2.24.0. Do not combine the packages without a deliberate port and compatibility tests.

Saleor remains a comparison fallback. Its official marketplace recipe requires the application layer to implement vendor identity, vendor portal, and vendor-level authorization.

Detailed Mercur fit, source findings, constraints, and security gates: [MERCUR_FIT_ASSESSMENT.md](./MERCUR_FIT_ASSESSMENT.md).

## 1. Mercur — first POC candidate

Repository: https://github.com/mercurjs/mercur

Source inspected:
- `packages/core/package.json`
- Seller and SellerMember models
- Offer model and offer pricing/inventory documentation
- Vendor global middleware and seller context
- Vendor offer and order middleware/routes
- Seller scope middleware and permission resolver
- Route-permission static test
- Payout documentation
- Current release history

### Strengths
- Public, non-archived repository; latest reviewed release commit was 2026-12-22.
- MIT-licensed open-source core.
- Seller onboarding and multi-member seller accounts.
- Shared master product catalog with seller-specific offers and inventory.
- Vendor dashboard and operator dashboard.
- Multi-seller checkout split into per-seller orders.
- Commission calculation and payout data/workflows.

### Limitations and gates
- Buyer business accounts and buyer-side RFQs/quotes still need IMPEX modules.
- Seller accounts have one settlement currency.
- Mercur's permission middleware grants all permissions if no permission resolver is configured; IMPEX must install a real fail-closed resolver and test roles.
- Core package 2.5.1 pins Medusa to >=2.22.3 <2.24.0.
- Advanced capabilities such as vendor KYC and some automated settlement/split payout features are listed under Enterprise; review exact boundaries before use.
- Trade Intelligence, landed cost, and external shipment intelligence remain custom IMPEX domains.

## 2. Medusa and its official B2B Starter — reference candidate

Repositories:
- Core: https://github.com/medusajs/medusa
- Current B2B starter: https://github.com/medusajs/b2b-starter

The current B2B starter is active and MIT-licensed. It includes company, employee, spending-limit, approval, and quote modules/workflows. The reviewed backend package uses Medusa 2.25.5.

### Important security review
The source review found company/employee route handlers where membership and role checks are not consistently visible. In particular, company-specific GET/update/delete and employee GET/delete paths need adversarial cross-company testing and hardening before reuse. Quote list/detail routes do filter by the authenticated customer ID.

### Compatibility warning
The B2B starter's Medusa 2.25.5 dependencies are outside Mercur 2.5.1's declared Medusa peer range. Use it as a source of design patterns only unless a compatible port is built and tested.

The older `medusajs/b2b-starter-medusa` repository is deprecated/archived. Do not start a new implementation from that old repository.

### Licensing boundary
Medusa core is MIT, but the current Enterprise License identifies RBAC/SSO materials and other Enterprise packages as commercial-license code. Do not copy or depend on those materials without a valid license.

## 3. Saleor — comparison fallback

Repositories:
- Core: https://github.com/saleor/saleor
- Dashboard: https://github.com/saleor/saleor-dashboard

### Strengths
- BSD-3-Clause core and dashboard.
- Mature GraphQL commerce core and dashboard.
- Official marketplace recipe and app/webhook extension model.

### Limitations
- Official marketplace recipe says vendor identity and vendor-based permissions are not built in.
- Vendor portal and vendor-level ownership enforcement must be implemented in the application layer.
- Saleor permissions documentation warns channel permissions are a soft visibility control, not a full object-level security boundary.
- Buyer company accounts, RFQ/quote negotiation, and supplier-specific marketplace workflows need substantial custom work.

## 4. Comparative conclusion

| IMPEX requirement | Mercur | Medusa B2B Starter | Saleor |
|---|---|---|---|
| Supplier accounts and teams | Existing | Custom | Custom |
| Shared catalog with competing seller offers | Existing | Custom | Marketplace recipe/custom |
| Vendor dashboard | Existing | Not marketplace vendor portal | Custom |
| Seller order splitting | Existing | Custom | Custom |
| Commission/payout foundation | Existing | Custom | Custom |
| Buyer company memberships | Custom | Existing pattern (security hardening needed) | Custom |
| RFQ and quote negotiation | Custom | Existing pattern (security hardening needed) | Custom |
| Trade Intelligence | Custom | Custom | Custom |
| Landed Cost | Custom | Custom | Custom |
| Shipment intelligence | Custom | Custom | Custom |
| Seller isolation | Built-in seller context and filters; verify roles | Must harden company/employee routes | Application-enforced |
| License | MIT core; Enterprise boundary applies | MIT starter/core; Medusa Enterprise boundary applies | BSD core/dashboard; ecosystem licenses vary |

## 5. Recommended next engineering action

Run a disposable Mercur-based spike first:
1. Install a compatible version of Mercur and Medusa.
2. Prove seller membership isolation and implement a fail-closed permission resolver.
3. Create two sellers and offers for the same master product.
4. Add a buyer-company/membership module.
5. Add a minimal RFQ/quote workflow and verify quote privacy.
6. Complete checkout and verify the per-seller order group.
7. Validate seller settlement currency, payout provider requirements, and custom module extension points.

Do not copy the Medusa B2B starter into Mercur without resolving the Medusa version mismatch. Do not copy any upstream source into IMPEX during the evaluation.

## Audit boundaries

This is source-level inspection and documentation review, not a full dependency vulnerability scan, legal opinion, live penetration test, or production deployment test. No third-party source was copied into IMPEX.
