# Reuse and Open-Source Audit

Audit date: 2026-12-27
Status: Preliminary source-level review; no external code has been copied into IMPEX.

## Executive result

The strongest immediate reuse opportunities are **design patterns from NEXAFAB-SyncCore** and a **carefully isolated supplier-discovery adapter inspired by directory-scraper**. Neither repository is an IMPEX foundation that should be copied wholesale.

For the commerce module, **Medusa is the first candidate to evaluate in a small proof of concept**. Saleor is a second candidate. Vendure remains possible for a hosted SaaS deployment, but its GPLv3 framework and paid B2B capability boundaries need a deliberate licensing/product decision before adoption.

Trade Intelligence, landed-cost calculation, shipment lifecycle, and IMPEX's business-account/tenant model remain domain-specific work.

## NEXAFAB-SyncCore — internal reuse candidate

Repository: https://github.com/NEXAFAB-git/NEXAFAB-SyncCore

Source inspected:
- `backend/app/models.py`
- `backend/app/services/canonical.py`
- `backend/app/services/event_bus.py`
- `backend/app/event_worker.py`
- `backend/app/config.py`
- `backend/app/main.py`
- `backend/tests/test_canonical.py`
- `backend/tests/test_event_processing.py`
- `backend/requirements.txt`
- `docker-compose.yml`

### Reusable patterns
- SQLAlchemy 2 async model conventions and PostgreSQL/asyncpg connectivity.
- Provider-neutral external record mapping concepts.
- Canonical normalization with explicit data-quality issues.
- Decimal-based price normalization.
- Durable RabbitMQ queues, retry attempts, dead-letter routing, and event status tracking.
- Provider adapters separated from API routes.
- Read-only previews and audit events before enabling writes.

### Limitations to resolve before reuse
- Existing models are for integrations and synchronization, not IMPEX marketplace, shipment, or trade-data domains.
- The inspected event/mapping models do not establish the business-tenant ownership and row-level authorization IMPEX requires.
- The event worker's Shopify product path intentionally parks events while SAP writes are unavailable; it is not a generic shipment or trade-intelligence processor.
- The current Compose file contains a machine-specific Windows environment-file path and development credentials. Do not copy it as IMPEX deployment configuration.
- The root tree inspected did not expose a LICENSE file. Treat this as internal NEXAFAB source, not a permissively licensed public dependency; confirm internal ownership and third-party dependency obligations before copying files.
- The README says SAP sandbox writes are disabled. Do not represent this code as a working SAP write connector.

### Decision
Reuse selected patterns and, after internal ownership/dependency review, potentially extract small utilities. Do not copy the application, database schema, Docker Compose file, or connector configuration wholesale.

## directory-scraper — supplier discovery reference

Repository: https://github.com/NEXAFAB-git/directory-scraper

Source inspected:
- `src/directory_scraper/engine.py`
- `src/directory_scraper/http.py`
- `src/directory_scraper/models.py`
- `src/directory_scraper/dedupe.py`
- `src/directory_scraper/recipes.py`
- `tests/test_engine.py`
- `pyproject.toml`
- `LICENSE`
- `SECURITY.md`

### Reusable patterns
- JSON-driven source recipes rather than hard-coded selectors.
- A normalized company record with source, profile URL, country, and category fields.
- Canonical-domain deduplication.
- Separate listing parsing and optional profile enrichment.
- Testable parsing functions and fake-fetcher tests.
- MIT license is declared in the project metadata and LICENSE file.

### Important restrictions and risks
- The current HTTP fetcher uses curl_cffi TLS impersonation and the project explicitly describes passing Cloudflare challenges. IMPEX must not use that mechanism to bypass access controls or anti-bot restrictions.
- The README places responsibility on operators to respect site terms and robots.txt. IMPEX discovery must use official APIs, licensed datasets, permission-based access, or sources whose terms explicitly allow the intended collection.
- The reviewed tests use controlled fixture HTML and fake fetchers; they do not establish that every directory recipe is currently reliable or that a target site's terms permit collection.
- Publicly visible business contact details still require source attribution, lawful-use review, minimization, and a process for correction/removal requests where applicable.

### Decision
The MIT-licensed parsing, recipe, normalized-record, and deduplication concepts are useful. If code is reused, remove the challenge-bypass transport and replace it with a compliant source adapter with domain allowlists, rate limits, robots/terms checks, provenance, and opt-out handling.

## Other NEXAFAB repositories reviewed at a structural level

| Repository | Observed technology / purpose | IMPEX decision |
|---|---|---|
| StartupPilot | C#/.NET WPF desktop application | Not a web-platform foundation |
| Smart-Attendance-System | Python face recognition, camera, embeddings, PostgreSQL | Not relevant to IMPEX; biometric subsystem should not be imported |
| TestDoer | Atlassian Forge/Jira test-management app, JavaScript | Not a platform foundation; small validation patterns are generic only |
| Universal-File-Converter | Repository structure inspected only in this pass | No reuse decision until relevant source is reviewed |

Structural inspection is not a full source, dependency, or security audit of these projects.

## Third-party commerce candidates

### Medusa
- Repository: https://github.com/medusajs/medusa
- Current repository describes an MIT-licensed open-source commerce core.
- Enterprise-only packages called out by the repository include RBAC, OIDC authentication, and audit features; these require a commercial agreement.
- Candidate strength: modular commerce building blocks and extensibility.
- IMPEX fit: worth a small proof of concept for catalog, cart/order, pricing, and extension boundaries. Confirm current marketplace/B2B needs and the exact package/license boundary before relying on enterprise packages.

### Saleor
- Repository: https://github.com/saleor/saleor
- Saleor Core is BSD-3-Clause; the Dashboard is also BSD-3-Clause.
- The Paper Next.js storefront is licensed FSL-1.1-ALv2, so do not assume the whole Saleor ecosystem has one permissive license.
- Candidate strength: mature GraphQL commerce core and extensible dashboard.
- IMPEX fit: evaluate the core and dashboard separately; treat the Paper storefront as a separate license decision.

### Vendure
- Repository: https://github.com/vendurehq/vendure
- Framework is GPLv3, with a plugin exception for separately distributed plugins. A hosted service where users only interact over the network is not, by itself, distribution under the GPLv3 explanation published by Vendure.
- Paid plans include a commercial framework license and proprietary B2B capabilities such as company accounts, quotes, contract pricing, account hierarchies, approvals, and audit logs.
- Candidate strength: TypeScript/NestJS/GraphQL extensibility and commerce domain customization.
- IMPEX fit: technically plausible, but only shortlist after reviewing whether IMPEX needs paid B2B capabilities and whether any on-premise/client distribution is planned.

## Recommended next engineering action

Build a time-boxed, throwaway commerce proof of concept with Medusa first and compare it against a Saleor core integration. Test only the requirements that matter to IMPEX:
1. Business/company accounts and user membership.
2. Supplier/product catalog modeling.
3. RFQ and quote extension points.
4. Multi-currency price representation.
5. Order lifecycle customization.
6. Tenant isolation and authorization.
7. API integration with the planned Python trade-intelligence and shipment domains.
8. License and enterprise-feature dependencies.

Do not make Medusa or Saleor the production foundation until this proof of concept and a source/dependency review are complete.

## Audit boundaries

This is a repository-source review, not a completed dependency vulnerability scan, penetration test, production deployment test, or legal opinion. No third-party source was copied into IMPEX as part of this audit.
