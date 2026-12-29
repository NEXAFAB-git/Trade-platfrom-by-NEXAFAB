# Reuse and Open-Source Audit

Audit date: 2026-12-29
Status: Preliminary source-level review; no third-party code has been copied into IMPEX.

## Executive result
The strongest internal reuse opportunities remain selected data-normalization, event-processing and provider-adapter patterns from NEXAFAB-SyncCore, plus compliant parsing and deduplication concepts from directory-scraper. Neither repository should be copied wholesale.

Saleor is the first commerce candidate for an isolated proof of concept. Its Python/Django core, GraphQL API and marketplace extension model align with the approved Python-backend direction. Saleor is not a turnkey international trade platform: IMPEX retains business accounts, supplier governance, RFQ/quotes, Trade Intelligence, Landed Cost and external Shipment Management.

## NEXAFAB-SyncCore
Repository: https://github.com/NEXAFAB-git/NEXAFAB-SyncCore

Potentially reusable patterns:
- SQLAlchemy async model and PostgreSQL/asyncpg conventions.
- Provider-neutral external record mapping and canonical normalization.
- Decimal-based price normalization.
- Durable RabbitMQ queues, retry attempts and dead-letter routing.
- Provider adapters separated from API routes.
- Read-only previews and audit events before enabling writes.

Limitations:
- Existing models are for synchronization, not IMPEX marketplace, shipment or trade-data domains.
- Existing models do not establish IMPEX business-tenant ownership and row-level authorization.
- Existing worker behavior is specialized to its connector use case.
- Existing Compose configuration contains machine-specific development settings and must not be copied.
- Confirm internal ownership and third-party dependency obligations before copying source.

Decision: reuse patterns selectively; do not copy the application, schema or deployment configuration wholesale.

## directory-scraper
Repository: https://github.com/NEXAFAB-git/directory-scraper

Potentially reusable patterns:
- JSON-driven source recipes.
- Normalized company records with source and profile metadata.
- Canonical-domain deduplication.
- Separate listing parsing and optional profile enrichment.
- Testable parsing functions and fixture-based tests.

Restrictions:
- Do not use challenge-bypass or anti-bot evasion to bypass access controls.
- Use official APIs, licensed datasets, permission-based access or sources whose terms allow the intended collection.
- Preserve source attribution, retrieval time and correction/removal handling.

Decision: parsing and deduplication concepts may be reused after license and source-terms review; source access must remain compliant.

## Saleor
Repositories:
- Core: https://github.com/saleor/saleor
- Dashboard: https://github.com/saleor/saleor-dashboard
- Local development platform: https://github.com/saleor/saleor-platform

Assessment:
- Saleor Core is Python/Django and BSD-3-Clause.
- Saleor Dashboard is a separate frontend application; frontend TypeScript is compatible with IMPEX's requirement.
- Saleor exposes GraphQL APIs and an App/webhook extension model.
- Its marketplace recipe requires custom vendor identity, vendor/operator portals and vendor-level authorization.
- Channel permissions are not a security boundary.
- Review each ecosystem component's license separately; do not assume every storefront or add-on shares the Core license.

Decision: evaluate Saleor Core and required extensions in an isolated POC. Keep custom IMPEX code outside Saleor Core and avoid a long-lived fork.

## Evaluation requirements
The Saleor POC must prove buyer/supplier identity mapping, supplier-owned product/offer/warehouse isolation, RFQ/quote privacy, negotiated order creation, multi-supplier fulfillment, multi-currency/unit handling, OIDC/webhook security, separate database ownership, upgrade behavior, licensing and operational effort.

## Audit boundaries
This is not a completed dependency vulnerability scan, penetration test, production deployment test or legal opinion.
