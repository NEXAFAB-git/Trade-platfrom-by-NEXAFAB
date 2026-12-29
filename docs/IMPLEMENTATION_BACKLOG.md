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
- [ ] Confirm the Python API framework and OIDC provider.
- [ ] Run the isolated Saleor runtime/API proof of concept.
- [ ] Approve or reject Saleor based on executable security and workflow evidence.

## Phase 1 — Python identity and business foundation
- [ ] Establish the Python application skeleton and environment configuration.
- [ ] Implement User, Business and BusinessMembership persistence using canonical SQL.
- [ ] Implement email/password registration, verification, sign-in and reset.
- [ ] Add rate limits, audit events and durable notification delivery.
- [ ] Add business-scoped authorization and adversarial cross-business tests.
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
- [ ] Implement supplier profiles, verification and approval.
- [ ] Implement product/offer ownership mapping to Saleor.
- [x] Implement authenticated RFQ creation, listing, closure, supplier invitations and supplier quote submission/review in IMPEX.
- [ ] Implement quote revisions/negotiation and quote acceptance with immutable commercial snapshots.
- [ ] Implement quote acceptance and immutable commercial snapshots.
- [ ] Implement supplier-specific order records and buyer-facing order grouping.
- [ ] Add buyer/supplier workflow and authorization tests.

## Phase 4 — Trade Intelligence
- [ ] Define provider adapters and source-provenance requirements.
- [ ] Implement exactly the eight approved initial filters.
- [ ] Define normalized import/export and shipment-data contracts.
- [ ] Add source coverage/freshness indicators and correction/removal handling.

## Phase 5 — Landed Cost
- [ ] Define versioned calculation inputs and outputs.
- [ ] Implement deterministic currency and unit normalization.
- [ ] Add tariff, tax, freight, insurance and handling components where reliable data exists.
- [ ] Preserve rate/source snapshots and assumptions.
- [ ] Add regression tests.

## Phase 6 — Shipment Management
- [ ] Define provider-neutral shipment and event contracts.
- [ ] Implement append-only shipment event history.
- [ ] Map provider statuses to an internal status vocabulary.
- [ ] Implement active-only dashboard queries and separate Shipment History.
- [ ] Map Saleor order/fulfillment IDs to IMPEX shipment records.

## Phase 7 — Release readiness
- [ ] Add Python formatting, static checks, unit tests and PostgreSQL integration tests.
- [ ] Add structured logs, health/readiness checks and alerting.
- [ ] Validate webhook idempotency and outbox/retry behavior.
- [ ] Review secrets, permissions, dependencies and retention.
- [ ] Prove staging deployment, database restore and full end-to-end acceptance.

## Working rule
Do not mark a task complete because files exist. Require implementation, tests and evidence. Do not connect production systems or process real funds without explicit approval.
