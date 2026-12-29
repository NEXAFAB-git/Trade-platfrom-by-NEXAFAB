# Commerce Engine Findings — Saleor

Audit date: 2026-12-29
Status: Documentation/source-level architecture review. No Saleor instance has been installed or connected to production.

## Executive assessment
Saleor is the current commerce-engine candidate for IMPEX because its core is Python/Django, exposes a GraphQL API, supports multi-warehouse inventory and granular permissions, and documents an extensible marketplace architecture.

Saleor is not a turnkey multivendor B2B trade platform. Its marketplace recipe expects the application to implement vendor identity, vendor portals, vendor-level authorization, operator workflows and commission/payment orchestration. IMPEX retains its trade-specific domains.

## Strengths
- Python/Django commerce core with PostgreSQL.
- Headless GraphQL API; the existing TypeScript frontend can continue to consume APIs.
- Catalog, variants, checkout, orders, warehouses and fulfillment primitives.
- Multi-channel and multi-currency commerce capabilities.
- App and webhook extension model that keeps custom code outside Saleor Core.
- Official marketplace recipe covering vendor modeling, warehouses, vendor portals and operator portals.
- OIDC support for centralized user login.

## Limitations and security requirements
- Vendor identity and vendor-level ownership are application responsibilities.
- Vendor and operator portals require custom apps, dashboard extensions or separate applications.
- Channel permissions are soft visibility controls, not an object-level security boundary.
- Multi-supplier checkout splitting and negotiated B2B order creation must be proven in the POC.
- RFQs, quote negotiation, Trade Intelligence, Landed Cost, external shipment tracking and IMPEX business memberships remain custom IMPEX domains.
- Saleor's standard dashboard is a TypeScript frontend, which is acceptable because the requirement is to remove TypeScript from the backend only.
- Review the license of each ecosystem component separately.

## Integration recommendation
Keep Saleor as a separate commerce engine. Build an IMPEX-owned Python modular backend and Python Saleor App/adapter. Communicate through GraphQL, webhooks and durable asynchronous jobs. Keep the IMPEX and Saleor PostgreSQL databases separate; never write directly to Saleor internal tables or fork its core for ordinary extensions.

See SALEOR_INTEGRATION_ARCHITECTURE.md and COMMERCE_POC_PLAN.md.

## Evidence boundaries
This is not a completed runtime POC, penetration test, dependency audit, production deployment or legal opinion. Vendor isolation, order splitting, negotiated pricing and webhook behavior remain subject to executable tests.
