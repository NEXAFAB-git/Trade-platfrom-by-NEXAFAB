# Commerce Engine Proof of Concept

Status: Planned evaluation. No engine has been selected or installed.

## Objective

Compare Medusa and Saleor as optional commerce foundations for IMPEX. The proof of concept must establish whether either engine reduces implementation effort without forcing IMPEX's trade-intelligence, landed-cost, shipment, or business-account domains into unsuitable abstractions.

## Candidates

### Medusa
- MIT-licensed commerce core.
- Enterprise-only packages identified by the upstream repository include RBAC, OIDC authentication, and audit capabilities; verify current package boundaries before use.
- Candidate for a TypeScript commerce module with custom workflows and integrations.

### Saleor
- BSD-3-Clause commerce core and dashboard.
- Paper storefront is separately licensed under FSL-1.1-ALv2; do not treat all ecosystem components as BSD.
- Candidate for GraphQL-first catalog, checkout, order, and dashboard capabilities.

Vendure is not included in the first hands-on comparison. It can be revisited if the team accepts its GPLv3 framework model and determines whether paid B2B extensions are needed.

## Test scope

Build the smallest throwaway vertical slice in each candidate:
1. Create a business/company account and associate two user identities.
2. Create a supplier business profile.
3. Publish a product listing with origin, unit, minimum order quantity, and price currency.
4. Create an RFQ containing a product and requested quantity.
5. Invite a supplier and submit a quote.
6. Accept the quote and create an order snapshot.
7. Expose the required data through a stable API for a separate IMPEX service.
8. Verify that a buyer cannot read another buyer's private RFQ, quote, or order.
9. Verify multi-currency and unit-basis behavior.
10. Verify extension points without modifying/forking upstream core.

## Evaluation scorecard

Score each criterion from 1 (poor) to 5 (excellent), recording evidence and implementation notes:
- Company accounts and membership fit
- Supplier/product catalog fit
- RFQ and quote extension effort
- Order lifecycle customization
- Multi-currency and unit normalization
- Authorization and tenant isolation
- API/webhook integration quality
- Database and operational complexity
- Upgrade path and ecosystem health
- License and commercial-feature exposure

Do not score from marketing pages alone. Run the vertical slice and record actual implementation effort.

## Decision gates

- **Pass:** all required workflows work, tenant isolation is proven by tests, and no essential capability depends on an unapproved paid package or incompatible license.
- **Conditional:** engine is useful for catalog/order primitives but RFQ, supplier accounts, or permissions need custom modules.
- **Reject:** core domain model requires extensive forks, access control cannot be proven, or licensing/operational cost defeats the reuse benefit.

## Explicit exclusions

- Do not build Trade Intelligence inside the commerce engine.
- Do not put landed-cost calculations into opaque checkout price hooks without an independently testable calculation service.
- Do not use commerce order status as the source of truth for shipment tracking.
- Do not copy upstream code into the IMPEX repository during the comparison.
- Do not select the production stack until the POC results and dependency/license review are documented.
