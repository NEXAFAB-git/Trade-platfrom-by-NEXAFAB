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

## Phase 4 — Trade Intelligence
- [x] Define the UN Comtrade provider adapter, official reporter/partner reference cache and source-provenance requirements for annual merchandise trade statistics.
- [x] Implement annual HS/import-export/origin-destination searches, including all-reporter/all-partner selection and transparent preview truncation.
- [x] Define the normalized annual import/export statistics contract and business-scoped search history.
- [x] Store provider mode, exact request URLs, retrieval timestamps, raw records, and preview truncation state.
- [x] Implement annual trend, adjacent-year growth, partner-market shares, HS breakdowns and transparent market signals without an opaque opportunity score.
- [ ] Add official tariffline ingestion, revision/correction reconciliation and demand/opportunity modelling beyond historical trade indicators.

## Phase 5 — Landed Cost
- [x] Define versioned calculation inputs and outputs.
- [x] Implement deterministic currency normalization using timestamped Frankfurter v2 reference-rate snapshots.
- [x] Implement freight, insurance, handling and other-charge inputs with deterministic customs-value, duty and tax formulas.
- [ ] Integrate reliable official destination-country tariff and tax rates; current duty/tax percentages are explicit user assumptions, not official rates.
- [x] Preserve rate/source snapshots, assumptions, formula version and partial-result metadata.
- [x] Add PostgreSQL-backed regression and tenant-isolation tests.

## Phase 6 — Shipment Management
- [x] Define provider-neutral shipment and event contracts.
- [x] Implement append-only shipment event history.
- [x] Map provider statuses to an internal status vocabulary.
- [x] Implement active-only dashboard queries, history queries and container/vessel/status/date filters.
- [x] Link shipments to IMPEX order IDs; Saleor remains optional and is not synchronized.
- [ ] Add live AIS position feeds and provider retry/reconciliation.

## Phase 7 — Release readiness
- [ ] Add Python formatting and static checks; unit and PostgreSQL integration suites are implemented for completed workflows.
- [ ] Add structured logs, health/readiness checks and alerting.
- [ ] Validate webhook idempotency and outbox/retry behavior.
- [ ] Review secrets, permissions, dependencies and retention.
- [ ] Prove staging deployment, database restore and full end-to-end acceptance.

## Working rule
Do not mark a task complete because files exist. Require implementation, tests and evidence. Do not connect production systems or process real funds without explicit approval.
