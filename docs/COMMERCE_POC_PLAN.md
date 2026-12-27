# Commerce Engine Proof of Concept

Status: Medusa-first disposable spike; Saleor retained as a comparison fallback. No production engine has been selected or installed.

## Objective

Measure whether an existing commerce foundation reduces IMPEX implementation effort without forcing trade intelligence, landed cost, shipment management, or supplier marketplace rules into unsuitable abstractions.

## Candidate priority

### 1. Medusa v2 + official B2B Starter (first spike)
- Current Medusa core and official B2B starter use MIT licensing for the reviewed core/starter source.
- Core includes product, customer, pricing, cart, order, payment, inventory, fulfillment, sales-channel, and workflow building blocks.
- Official B2B starter provides company, employee, spending-limit, approval, and quote workflows.
- Enterprise-only RBAC/SSO packages have a separate commercial-license boundary. Do not copy or depend on those materials without a valid license.
- The B2B starter is a buyer-side B2B commerce starter, not a complete multi-supplier marketplace.

**Security gate:** Source inspection found company/employee route handlers where membership and role checks are not consistently visible. Do not copy or deploy the starter unmodified. First implement adversarial cross-company tests and harden every company/employee route.

### 2. Saleor (fallback comparison)
- BSD-3-Clause core and dashboard.
- Paper storefront has a separate license and must be reviewed independently.
- Official marketplace recipe requires vendor identity, vendor portal, and vendor-level authorization to be implemented at the application layer.
- Channel permissions are not a full object-level tenant isolation boundary.

### Deferred
Vendure is excluded from the first hands-on comparison because its GPLv3 framework model and paid B2B capabilities need a separate licensing/product decision.

Detailed evidence and source-level caveats: [COMMERCE_ENGINE_FINDINGS.md](./COMMERCE_ENGINE_FINDINGS.md).

## Medusa spike scope

Build in a disposable branch/environment with synthetic data only.

### Slice A — buyer identity and company isolation
1. Create two buyer companies and two users per company.
2. Assign a company admin and a regular employee in each company.
3. Verify users can retrieve only their own company and coworkers.
4. Verify regular employees cannot invite/remove users or change company settings.
5. Attempt cross-company GET, update, and delete by substituting company and employee IDs in paths and request bodies.
6. Verify failures do not disclose whether another company's record exists.

### Slice B — supplier marketplace boundary
1. Create two supplier businesses.
2. Create listings owned by each supplier.
3. Verify suppliers can only create, update, and archive their own listings.
4. Verify buyers can discover approved public listings but cannot read supplier administration data.
5. Verify operator-only supplier approval and moderation paths.

### Slice C — RFQ and quote lifecycle
1. Buyer company creates an RFQ with multiple line items and explicit units.
2. RFQ is shared only with selected suppliers.
3. Each supplier submits its own quote.
4. Buyer compares quotes while preserving original currency, unit basis, validity, and delivery terms.
5. Buyer accepts one quote and creates an immutable order snapshot.
6. Other suppliers cannot read competitor quotes or private RFQ communications.

### Slice D — integration boundaries
1. Expose commerce data through documented APIs/events.
2. Confirm a separate IMPEX domain service can integrate without direct database coupling.
3. Verify custom modules and workflows can be added without forking Medusa core.
4. Confirm the spike does not require enterprise-only code.

## Evaluation scorecard

Score each criterion from 1 (poor) to 5 (excellent), with evidence and implementation notes:
- Company accounts and membership fit
- Supplier ownership and vendor portal fit
- RFQ and quote extension effort
- Order lifecycle customization
- Multi-currency and unit normalization
- Authorization and tenant isolation
- API/webhook integration quality
- Database and operational complexity
- Upgrade path and ecosystem health
- License and commercial-feature exposure
- Actual engineering time saved versus custom implementation

Do not score from marketing pages alone. Run the vertical slice and record actual implementation effort.

## Decision gates

- **Pass:** all required workflows work, negative authorization tests pass, no essential capability depends on unapproved paid packages, and no core fork is required.
- **Conditional:** commerce primitives are useful but supplier/RFQ/permissions need custom modules with a manageable maintenance burden.
- **Reject:** access control cannot be proven, hardening requires extensive invasive changes, or license/operational cost defeats reuse.

## Explicit exclusions

- Do not build Trade Intelligence inside the commerce engine.
- Do not put landed-cost calculations into opaque checkout hooks without an independently testable calculation service.
- Do not use commerce order status as the source of truth for shipment tracking.
- Do not copy upstream code into IMPEX during evaluation.
- Do not use production/customer data in the spike.
- Do not select the production stack until POC results and dependency/license review are documented.
