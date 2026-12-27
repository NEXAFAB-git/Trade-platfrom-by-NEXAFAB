# IMPEX — International Trade Platform

IMPEX is a B2B international trade platform bringing together product and supplier discovery, trade intelligence, landed-cost estimation, and shipment operations.

## Core pillars

- **Marketplace:** discover products and suppliers, compare offers, submit RFQs, and manage orders.
- **Trade Intelligence:** search import/export and shipment information using the agreed initial filters.
- **Landed Cost:** transparent, explainable estimates of import costs and duties; estimates are not official customs rulings.
- **Shipment Management:** monitor active shipments and their current status. Completed shipments belong in a separate Shipment History view.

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

- Email and password registration
- Required email verification
- Secure password hashing
- Password recovery and reset
- Unique user IDs and business-associated accounts

Social login and OTP login are outside the initial scope.

## Project documentation

- [Product scope](docs/PRODUCT_SCOPE.md)
- [Architecture principles](docs/ARCHITECTURE_DECISIONS.md)
- [Domain model](docs/DOMAIN_MODEL.md)
- [Reuse and open-source audit](docs/REUSE_AUDIT.md)
- [Commerce engine findings](docs/COMMERCE_ENGINE_FINDINGS.md)
- [Mercur fit assessment](docs/MERCUR_FIT_ASSESSMENT.md)
- [Authorization test matrix](docs/AUTHORIZATION_TEST_MATRIX.md)
- [Commerce proof-of-concept plan](docs/COMMERCE_POC_PLAN.md)
- [Implementation backlog](docs/IMPLEMENTATION_BACKLOG.md)

## Engineering principles

Build in tested milestones, keep domain modules clearly separated, enforce business-level data isolation on the server, preserve source provenance, and use deterministic calculations for cost estimates. Reuse existing projects only after reviewing their source code, license, maintenance status, and security implications.

The production technology stack remains provisional until the commerce proof of concept and security tests are complete.


## Database schema

The canonical IMPEX database schema and migration rules live in [`database/schema/README.md`](database/schema/README.md). `main` is the schema source of truth; spike environments must test the same migrations against isolated databases.
