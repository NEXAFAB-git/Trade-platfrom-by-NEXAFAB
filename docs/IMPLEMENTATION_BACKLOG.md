# IMPEX Initial Implementation Backlog

Status: Planning backlog derived from the current product scope, domain model, and reuse audit. Items are ordered by dependency, not a promise that all are in progress.

## Phase 0 — Foundation and decisions

- [x] Create repository baseline and product scope.
- [x] Record initial architecture principles.
- [x] Inspect relevant NEXAFAB repositories at source level.
- [x] Record reuse and open-source license findings.
- [x] Draft the stack-neutral IMPEX domain model.
- [x] Define the Medusa/Saleor commerce proof-of-concept plan.
- [x] Compare current Medusa B2B starter and Saleor marketplace source/documentation.
- [x] Inspect Mercur multi-vendor marketplace source, runtime, license, and permission model.
- [x] Record Mercur fit, compatibility, currency, payout, and security constraints.
- [x] Create isolated `spike/mercur-poc` branch and bootstrap runbook.
- [x] Record Medusa B2B starter authorization gaps requiring hardening.
- [x] Define cross-business authorization and supplier-ownership test matrix.
- [x] Draft isolated Mercur permissions module, explicit seller-role grants, seller lifecycle gate, and fail-closed middleware patch proposal (source prototype only; not runtime-validated).
- [ ] Scaffold disposable Mercur spike with synthetic data.
- [ ] Implement fail-closed Mercur permission resolver and buyer-business authorization.
- [ ] Add and pass negative cross-company and cross-supplier authorization tests.
- [ ] Run the commerce proof of concept and record measured results.
- [ ] Confirm production architecture and technology stack.
- [ ] Review data-source licensing and coverage for each intended trade-data market.

## Phase 1 — Identity and business foundation

Before reusing any commerce starter, prove company membership and role enforcement with adversarial tests. The Medusa B2B starter source review found company/employee routes that need explicit verification and hardening; see `docs/COMMERCE_ENGINE_FINDINGS.md`.

- [ ] Implement email/password registration and sign-in.
- [ ] Add secure password hashing and rate-limited authentication endpoints.
- [ ] Add email verification with expiring, single-use tokens.
- [ ] Add password reset with expiring, single-use tokens.
- [ ] Implement User, Business, and BusinessMembership persistence.
- [ ] Add server-side authorization tests proving business-to-business isolation.
- [ ] Add schema migrations and automated database tests.

Acceptance criteria:
- Unverified accounts cannot access protected business workflows.
- Passwords and verification/reset tokens are never stored in plaintext.
- A user cannot access another business's private records by changing an identifier.
- All authorization checks occur server-side.

## Phase 2 — Marketplace foundation

- [ ] Implement supplier business profiles and approval states.
- [ ] Implement product catalog and supplier listings.
- [ ] Implement offer prices with currency, unit basis, and validity.
- [ ] Implement RFQ, RFQ items, supplier invitations, and supplier quotes.
- [ ] Implement order creation from an accepted quote snapshot.
- [ ] Add workflow and permission tests for buyer and supplier roles.

Acceptance criteria:
- Buyer and supplier private data remain isolated.
- Quotes preserve original currency, unit basis, validity, and commercial terms.
- Accepted order lines preserve the accepted quote snapshot.

## Phase 3 — Trade Intelligence foundation

- [ ] Define source-provider adapters and provenance requirements.
- [ ] Implement the exact eight approved initial search filters.
- [ ] Define normalized import/export and shipment-data record contracts.
- [ ] Add provider coverage and freshness indicators.
- [ ] Add source attribution and correction/removal handling.

Acceptance criteria:
- No unapproved filters are introduced.
- Each returned record identifies its provider/source and retrieval time where available.
- Missing provider coverage is shown honestly rather than inferred.

## Phase 4 — Landed Cost foundation

- [ ] Define versioned calculation inputs and outputs.
- [ ] Implement deterministic currency/unit normalization.
- [ ] Add tariff, tax, freight, insurance, and handling components as supported by reliable data.
- [ ] Preserve source/rate snapshots and calculation assumptions.
- [ ] Add regression tests using reviewed example scenarios.

Acceptance criteria:
- Every estimate is explainable and reproducible from stored inputs and rate snapshots.
- Currency and unit basis are explicit.
- Results are clearly marked as estimates, not official customs rulings.

## Phase 5 — Shipment Management foundation

- [ ] Define provider-neutral shipment and shipment-event contracts.
- [ ] Implement append-only shipment event history.
- [ ] Map provider statuses to a documented internal status vocabulary.
- [ ] Implement active-only dashboard queries.
- [ ] Implement separate Shipment History queries for completed/delivered shipments.
- [ ] Add tests for status transitions and dashboard/history separation.

Acceptance criteria:
- Main dashboard excludes completed/delivered shipments and historical aggregate metrics.
- Shipment detail retains its event history.
- Provider-reported events preserve source identifiers and timestamps.

## Phase 6 — Release readiness

- [ ] Add CI for formatting, static checks, unit tests, and integration tests.
- [ ] Add structured logging and health/readiness checks.
- [ ] Add database backup/restore procedure.
- [ ] Review secrets, permissions, dependency vulnerabilities, and data retention.
- [ ] Deploy a staging environment and run end-to-end acceptance tests.

## Working rule

Do not mark a task complete because files exist. Require implementation, tests, and evidence. Do not start a dependent phase while a blocking architecture decision remains unresolved.
