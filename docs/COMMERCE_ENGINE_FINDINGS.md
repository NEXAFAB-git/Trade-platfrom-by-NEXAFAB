# Commerce Engine Findings — Saleor

Audit date: 2026-12-29
Status: Documentation/source-level architecture review. No Saleor instance has been installed or connected to production.

## Executive assessment
Saleor is the current commerce-engine candidate for IMPEX because its core is Python/Django, exposes a GraphQL API, supports multi-warehouse inventory and granular permissions, and documents an extensible marketplace architecture.

Saleor is not a turnkey multivendor B2B trade platform. Its marketplace recipe expects the application to implement vendor identity, vendor portals, vendor-level authorization, operator workflows and commission/payment orchestration. IMPEX retains its trade-specific domains.

## Version and source-level inspection

At this audit date, the latest stable Saleor Core release is 3.23.56. Its release-tagged project metadata declares Python >=3.12,<3.13 and BSD-3-Clause licensing. Pin a release tag rather than the development main branch; select the matching supported Dashboard release separately.

The inspected 3.23.56 source files include product, warehouse, order, App and webhook models:
- Product and variant models support metadata and external references.
- Warehouse and stock models provide channel-aware inventory associations.
- Orders contain order lines and can have multiple fulfillments.
- The App model has explicit permission assignments; App tokens are stored using Django password hashing.
- Webhook records support a secret key and GraphQL subscription query for event payloads.
- The inspected core product, warehouse and order models do not provide a complete vendor-ownership/tenant-isolation model. IMPEX must supply that layer.

These findings support Saleor as a commerce engine, not as the owner of IMPEX supplier governance.

## Strengths
- Python/Django commerce core with PostgreSQL.
- Headless GraphQL API; the existing TypeScript frontend can continue to consume APIs.
- Catalog, variants, checkout, orders, warehouses and fulfillment primitives.
- Multi-channel and multi-currency commerce capabilities.
- App and webhook extension model that keeps custom code outside Saleor Core.
- Official marketplace recipe covering vendor modeling, warehouses, vendor portals and operator portals.
- OIDC support for centralized user login.

## Marketplace fulfillment pattern

Saleor's official marketplace recipe describes associating a vendor reference with a product variant attribute, reading that reference from order lines, and using it to implement vendor-specific fulfillment. This is a useful starting pattern for IMPEX: one buyer-facing Saleor order can potentially contain lines from multiple suppliers and be fulfilled separately by vendor. The application must implement the vendor mapping, portal filtering and authorization; this pattern does not create a native vendor security boundary.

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
