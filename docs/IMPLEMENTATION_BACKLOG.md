# IMPEX Initial Implementation Backlog

Status: Rebased on the approved Python-backend direction and Saleor as the first commerce proof-of-concept candidate.

## Phase 0 — Repository and architecture
- [x] Record product scope and initial trade filters.
- [x] Define the stack-neutral IMPEX domain model.
- [x] Define canonical PostgreSQL schema and isolated main/spike database rule.
- [x] Remove the former TypeScript commerce backend and marketplace spike from the current main tree.
- [x] Convert canonical schema migrations to SQL and the migration runner to Python.
- [x] Close obsolete commerce/backend integration pull requests.
- [x] Document Saleor integration boundaries and POC gates.
- [x] Select Django as the Python API framework; native email/password identity is implemented. Shared OIDC mapping remains deferred until a concrete production commerce integration requires it.
- [x] Run the isolated Saleor 3.23.56 runtime/API proof of concept with synthetic data and live GraphQL integration tests.
- [ ] Approve or reject Saleor based on executable security and workflow evidence.

## Phase 1 — Python identity and business foundation
- [x] Establish the Django application skeleton, WSGI entry point and environment configuration.
- [x] Implement User, Business and BusinessMembership persistence using canonical SQL.
- [x] Implement email/password registration, verification, sign-in, session management and password reset.
- [x] Add rate limits, audit events and encrypted durable email outbox delivery.
- [x] Add business-scoped authorization and cross-business isolation tests.
- [ ] Evaluate shared OIDC identity mapping for Saleor.

Acceptance: unverified accounts cannot use protected workflows; credentials/tokens are never stored in plaintext; users cannot access another business's private records by changing IDs; authorization is server-side.

## Phase 2 — Saleor commerce proof of concept
- [ ] Run a pinned stable Saleor 3.x development stack with synthetic data.
- [ ] Build a Python GraphQL/webhook adapter using server-held App credentials.
- [ ] Model two suppliers, memberships, offers and warehouses.
- [ ] Build vendor and operator portal proof-of-concept screens.
- [ ] Prove supplier object isolation and buyer privacy.
- [ ] Prove accepted RFQ/quote snapshots can become Saleor commerce records.
- [ ] Compare multi-supplier order and fulfillment models.
- [ ] Record runtime, upgrade, licensing and operational findings.

## Phase 3 — Marketplace and RFQ
- [x] Implement supplier profiles, verification and approval.
- [x] Implement IMPEX product and offer ownership; Saleor IDs remain optional.
- [x] Implement authenticated RFQ creation, listing, closure, supplier invitations and supplier quote submission/review in IMPEX.
- [x] Implement single-award quote acceptance and immutable accepted-commercial snapshots.
- [x] Implement immutable numbered supplier quote revisions, supersession chains and revision notes before award.
- [ ] Implement multi-party negotiation messages/attachments and notifications.
- [x] Implement supplier-specific IMPEX order records, immutable line snapshots, buyer/supplier views and append-only status events on quote acceptance.
- [ ] Implement idempotent Saleor order synchronization and reconciliation (no production commerce calls are made).
- [x] Add buyer/supplier workflow and authorization tests.

## Phase 4 ? Trade Intelligence
- [x] Implement four source adapters: HMRC OTS, Eurostat Comext, U.S. Census and UN Comtrade, with source-specific reporter/partner semantics, periods, currencies and provenance.
- [x] Implement automatic, explicit and all-eligible provider selection; preserve provider identity, source URLs, filter coverage and partial provider failures.
- [x] Implement source-native country/partner reference endpoints and cached UN Comtrade reporter/partner-area references.
- [x] Implement annual and monthly searches, business-scoped history, raw source records, retrieval timestamps, estimation/suppression and truncation metadata.
- [x] Implement annual UN Comtrade analysis: trends, adjacent-year growth, partner shares, HS breakdowns and transparent historical trade-flow signals.
- [x] Explicitly report container/vessel/shipment filters as unsupported by aggregate trade-statistics sources; do not fabricate operational shipment data.
- [ ] Add official tariffline ingestion from licensed trade sources, correction/revision reconciliation and opportunity modelling beyond historical trade indicators.
- [ ] Record and verify each provider's source-use permission evidence before enabling customer-facing access; all remain disabled by default.

## Phase 5 ? Landed Cost
- [x] Define versioned calculation inputs and outputs with FX snapshot provenance.
- [x] Implement currency normalization, freight, insurance, handling and other-charge inputs with deterministic customs-value, duty and tax formulas.
- [x] Implement tariff source registry, source-review workflow, CSV import command, effective-dated schedules and component-level tariff calculator.
- [x] Preserve rate/source snapshots, assumptions, formula version and partial-result metadata; unsupported components do not produce false complete estimates.
- [ ] Obtain and review actual destination-country tariff schedules and tax rules before importing/activating source data; no source is approved or enabled by default.
- [x] Add PostgreSQL-backed regression and tenant-isolation tests.

## Phase 6 ? Shipment Management
- [x] Define provider-neutral shipment and event contracts linked to IMPEX order IDs.
- [x] Implement append-only shipment event history, status mapping, active/history queries and container/vessel/status/date filters.
- [x] Implement optional Vizion container-reference integration and authenticated webhook delivery/idempotency handling.
- [x] Add shipment webhook duplicate-delivery and duplicate-milestone regression tests.
- [ ] Add licensed live AIS position feeds, provider retry/reconciliation and carrier coverage monitoring.

## Phase 7 ? Runtime and release readiness
- [x] Add non-root Python/Gunicorn Docker image, pinned runtime dependencies and local-only Compose stack with separate migration/API/email-worker services.
- [x] Add liveness/readiness endpoints, request IDs and structured JSON HTTP logs.
- [x] Add continuous email-outbox worker with bounded polling, graceful SIGTERM/SIGINT handling and retry behavior.
- [x] Add CI coverage for health, outbox worker and shipment webhook tests; validate Compose configuration and Docker image build in CI.
- [ ] Complete local Docker image build and Compose smoke test after Docker Desktop Linux engine is started.
- [ ] Add image vulnerability scanning, base-image digest pinning, production object storage/retention, staging deployment, backup/restore rehearsal and end-to-end acceptance.

## Working rule
Do not mark a task complete because files exist. Require implementation, tests and evidence. Do not connect production systems or process real funds without explicit approval.
