# IMPEX — International Trade Platform

IMPEX is a B2B international trade platform for product and supplier discovery, trade intelligence, landed-cost estimation and shipment operations.

## Approved technology direction
- Backend: Python only for IMPEX-owned server-side application logic.
- Commerce candidate: Saleor Core (Python/Django), subject to an isolated proof of concept.
- Frontend: existing TypeScript frontend remains unchanged.
- Data: PostgreSQL, with separate IMPEX-owned and Saleor-owned databases.
- Integration: GraphQL APIs, Saleor Apps and webhooks; no direct writes to Saleor's internal database.

This repository contains the Django-based IMPEX backend application, canonical PostgreSQL schema/migrations, business API endpoints and the separate Saleor integration proof of concept. The frontend is maintained separately.

## Implemented backend domains
- Authentication, email verification, password recovery, sessions and business memberships/invitations.
- Company verification and reviewer workflows.
- Normalized product catalog, categories, HS-code references and verified supplier marketplace.
- Importer profiles and private sourcing requirements.
- RFQ creation, supplier invitations, versioned supplier quote revisions, quote acceptance, immutable commercial snapshots and supplier-specific IMPEX order records with status history.
- Versioned landed-cost estimates with per-component FX provenance and explicit partial-result handling.
- Annual UN Comtrade trade-statistics search, source-backed reporter/partner references, all-partner queries, partner-market rankings and historical trade-flow analysis.
- Shipment and container records, manual/provider events, optional Vizion webhook tracking and active/history search APIs.
- Annual merchandise trade-statistics search through UN Comtrade, with persisted source records and business-scoped history.

UN Comtrade annual trade statistics and supplier-specific IMPEX order workflows are implemented on development branches. External manufacturer discovery, shipment intelligence (container/vessel/status), official tariff integrations, supplier-specific order synchronization and live AIS position feeds and advanced provider reconciliation remain under development. The API is not yet deployed as a production service. The API is not yet deployed as a production service.

## Core pillars
- Marketplace: discover products and suppliers, compare offers, submit RFQs and manage orders.
- Trade Intelligence: search import/export and shipment information using the agreed initial filters.
- Landed Cost: transparent, explainable import-cost estimates; estimates are not official customs rulings.
- Shipment Management: monitor active shipments and current status. Completed shipments belong in a separate Shipment History view.

## Locked initial Trade Intelligence filters
1. HS Code / Product
2. Import / Export
3. Origin Country
4. Destination Country
5. Container ID
6. Vessel Name / IMO
7. Shipment Status
8. Date Range

Keep the initial filter set minimal; add filters only when explicitly approved.

## Account foundations
- Email/password registration and required email verification.
- Secure password hashing and password recovery.
- Unique user IDs and business-associated accounts.
- Server-side business-level authorization.

## Database schema
The canonical IMPEX PostgreSQL schema is maintained under database/schema as ordered SQL migrations. Main and spike environments use separate physical databases with identical migration files. Saleor owns a separate database and schema.

## Project documentation
- Product scope: docs/PRODUCT_SCOPE.md
- Architecture decisions: docs/ARCHITECTURE_DECISIONS.md
- Domain model: docs/DOMAIN_MODEL.md
- Saleor integration architecture: docs/SALEOR_INTEGRATION_ARCHITECTURE.md
- Commerce findings: docs/COMMERCE_ENGINE_FINDINGS.md
- Commerce POC plan: docs/COMMERCE_POC_PLAN.md
- Authorization test matrix: docs/AUTHORIZATION_TEST_MATRIX.md
- Implementation backlog: docs/IMPLEMENTATION_BACKLOG.md
- Importer entity: docs/IMPEX_IMPORTER_ENTITY.md
- RFQ and quotations: docs/IMPEX_RFQ_QUOTATIONS.md
- Landed cost: docs/IMPEX_LANDED_COST.md
- Trade intelligence: docs/IMPEX_TRADE_INTELLIGENCE.md
- Orders: docs/IMPEX_ORDERS.md
- Shipment management: docs/IMPEX_SHIPMENT_MANAGEMENT.md
- Supplier discovery: docs/IMPEX_SUPPLIER_DISCOVERY.md
- Reuse audit: docs/REUSE_AUDIT.md

## Engineering principles
Build in tested milestones, keep domain modules clearly separated, enforce business-level data isolation on the server, preserve source provenance, and use deterministic calculations for cost estimates. Reuse existing projects only after reviewing source code, license, maintenance status and security implications.
