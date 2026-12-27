# Commerce Engine Findings — Medusa vs Saleor

Audit date: 2026-12-27
Status: Source-level comparison. No third-party code has been copied or deployed.

## Executive decision

**Advance Medusa to the first hands-on proof of concept. Keep Saleor as the comparison candidate, not the preferred foundation at this stage.**

This is a provisional engineering decision, not production approval.

The decisive factor is that Medusa has a current, active, official MIT-licensed B2B starter with concrete company, employee, quote, approval, and spending-limit modules. Saleor has a documented marketplace recipe, but vendor-specific authorization and the vendor portal are explicitly left to the application layer. IMPEX would still need custom supplier/vendor workflows on Medusa, but it can start from more of the buyer-side B2B workflow.

## 1. Medusa source findings

Repositories inspected:
- Core: https://github.com/medusajs/medusa
- Official B2B starter: https://github.com/medusajs/b2b-starter

The current B2B starter repository is active (not archived), uses Medusa v2.25.5 dependencies in its backend package, and declares MIT licensing.

Source inspected:
- `apps/backend/package.json`
- Company and Employee models
- Quote and Approval models
- Store company and quote API middleware/routes
- Quote creation workflow
- Cart completion validation hook
- Quote integration tests

### Existing capabilities in the starter
- Company records with multiple employees.
- Employee admin flag and spending limit.
- Customer-linked employee accounts.
- Company approval settings and approval workflow.
- Quote lifecycle with merchant/customer negotiation states.
- Quote messages and draft-order/order-edit workflow.
- Integration tests for quote creation, retrieval, and acceptance.

### Important distinction
These company accounts are buyer-side customer organizations. They do **not** implement a complete multi-supplier marketplace. IMPEX still needs a supplier business/listing model, supplier-side permissions, RFQ distribution, quote comparison, and buyer/seller transaction boundaries.

### Security review — do not adopt unmodified
The source review identified authorization gaps that must be resolved before any production reuse:

1. In `apps/backend/src/api/store/companies/middlewares.ts`, the store company routes require customer authentication, but the company-specific GET/POST/DELETE routes do not consistently add a company-admin or membership guard.
2. In `apps/backend/src/api/store/companies/[id]/route.ts`, GET retrieves a company by the supplied ID without visibly checking that the authenticated customer is a member of that company. POST updates by supplied ID; DELETE deletes by supplied ID.
3. In `apps/backend/src/api/store/companies/[id]/employees/[employeeId]/route.ts`, the GET and DELETE handlers do not visibly enforce that the caller belongs to the company in the URL. The middleware adds a company-admin guard for POST, but not for those GET/DELETE methods.
4. The quote list and quote retrieval routes do explicitly filter by the authenticated customer ID, which is a stronger ownership pattern. That does not establish safety for every related route or workflow.
5. The repository has integration tests for the quote workflow, but this source pass did not establish negative cross-company authorization coverage for the company/employee routes.

These are source-review findings, not a live penetration test. Verify the exact deployed commit and reproduce with adversarial integration tests before drawing a final vulnerability conclusion.

**IMPEX requirement:** every company, employee, supplier listing, RFQ, quote, order, document, and background workflow must be scoped to the authenticated business membership and role. Never trust a path ID or client-supplied business ID as authorization.

### Medusa licensing boundary
The core repository describes an open-core model. The core MIT license does not cover all enterprise packages. The current Enterprise License identifies RBAC and SSO materials as commercial-license code. IMPEX must not copy or depend on enterprise-only source unless a valid commercial license is obtained. Use independently implemented authorization and standard MIT modules where possible.

## 2. Saleor source and documentation findings

Repositories inspected:
- Core: https://github.com/saleor/saleor
- Dashboard: https://github.com/saleor/saleor-dashboard

License evidence:
- Core and dashboard declare BSD-3-Clause.
- The Paper storefront is separately licensed and must be evaluated independently.

Official Saleor marketplace recipe:
- https://docs.saleor.io/recipes/marketplace

The recipe states that Saleor does not provide a built-in vendor entity or vendor-based permissions. Vendor access rules must be enforced by the application, and a separate vendor portal must be built. The recipe explicitly warns that OIDC alone does not authorize a vendor to modify only its own resources.

Saleor permissions documentation also warns that channel permissions are a soft visibility control, not a complete object-level security boundary.

### IMPEX impact
Saleor is technically capable and its marketplace recipe is relevant, but IMPEX would need to build:
- Vendor/supplier identity and membership model.
- Vendor portal and role/permission enforcement.
- Supplier ownership checks on every product/listing mutation.
- RFQ and quote negotiation model.
- Buyer organization and multi-user purchasing model.
- Marketplace operator workflows.

This is a substantial custom layer for IMPEX's central marketplace use case.

## 3. Comparative conclusion

| IMPEX requirement | Medusa B2B Starter | Saleor |
|---|---|---|
| Buyer company accounts | Existing custom module in starter | Custom application model required |
| Company employees | Existing custom module in starter | Custom application model required |
| Buyer spending limits | Existing starter workflow | Custom application logic |
| Approval workflow | Existing starter workflow | Custom application logic |
| Quote negotiation | Existing quote module/workflow | Custom application logic |
| Multi-supplier marketplace | Custom supplier module still required | Official marketplace recipe, but app-level vendor security/portal required |
| Product/order commerce primitives | Native modules | Native core |
| Tenant isolation | Must harden and independently prove | Must implement at app layer; channel permissions alone are insufficient |
| License | MIT core/starter; enterprise boundary applies | BSD-3-Clause core/dashboard; other ecosystem parts need separate review |

## 4. Next proof-of-concept scope

Build a disposable Medusa-based spike and do not connect it to production data.

### Slice A — identity and company isolation
1. Create two buyer companies and two users per company.
2. Give each company an admin and a regular employee.
3. Verify users can only retrieve their own company and coworkers.
4. Verify regular employees cannot invite/remove users or change company settings.
5. Attempt cross-company GET, update, and delete by substituting IDs in paths and request bodies.
6. Verify unauthorized requests fail without revealing whether another company's record exists.

### Slice B — supplier marketplace boundary
1. Create two supplier businesses.
2. Create listings owned by each supplier.
3. Verify suppliers can only create/update/archive their own listings.
4. Verify buyers can discover public/approved listings but cannot access private supplier administration data.
5. Verify operator-only approval and moderation paths.

### Slice C — RFQ and quote
1. Buyer company creates an RFQ.
2. RFQ is shared only with selected suppliers.
3. Each supplier submits its own quote.
4. Buyer compares offers with currency and unit basis preserved.
5. Buyer accepts one quote and creates an order snapshot.
6. Other suppliers cannot read competitor quotes.

### Pass criteria
- All negative authorization tests pass.
- No essential workflow requires copying enterprise-only code.
- Custom modules do not require forking Medusa core.
- A measured implementation estimate shows that Medusa materially reduces work versus a custom commerce backend.

## 5. Decision gate

Medusa is the first candidate for a throwaway spike because the active official B2B starter covers more of the buyer-side workflow. **Do not copy the starter wholesale.** Extract concepts and implement hardened IMPEX-specific modules after the negative authorization tests.

If the authorization hardening becomes invasive, or if the B2B starter proves unsuitable for the marketplace model, compare a custom Medusa integration against Saleor again before production selection.

## Audit boundaries

This is source-level inspection and documentation review, not a full dependency vulnerability scan, legal opinion, live security test, or deployment test. No code from Medusa or Saleor has been copied into IMPEX.
