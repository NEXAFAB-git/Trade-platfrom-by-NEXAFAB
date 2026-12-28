# Mercur Proof-of-Concept Spike

Branch: `spike/mercur-poc`
Tracking issue: https://github.com/NEXAFAB-git/Trade-platfrom-by-NEXAFAB/issues/1

This is an integration-first development branch for the IMPEX commerce foundation—not a separate product or a disposable rewrite. The work must remain straightforward to merge into `main`. Use synthetic data only. Do not merge until the acceptance gates pass.

## Merge-first development rules

- Treat the latest `main` as the integration baseline; keep this branch synchronized and resolve conflicts here, not during the final merge.
- Keep new work additive under `spikes/mercur/` until a feature has passed its acceptance gates. Do not rewrite or duplicate existing IMPEX application contracts.
- Integrate through explicit adapters and stable interfaces. Reuse existing IMPEX identity, RabbitMQ messaging, and shipment capabilities rather than creating competing systems.
- Keep Mercur/Medusa commerce concerns and Redis infrastructure behind a bounded commerce integration. Do not move IMPEX agent messaging onto Redis or replace RabbitMQ.
- Keep commits small and feature-focused. Avoid formatting or unrelated changes to existing application files.
- Run the pinned-upstream build and authorization suite on every spike push and PR to `main`; review the PR diff for accidental changes outside the agreed scope.
- Before merge, move only accepted modules and integration wiring into their final production paths, then run the complete IMPEX CI suite against the combined tree.
- See [Merge readiness and integration contract](./MERGE_READINESS.md) for the merge sequence and hard gates.

## Runtime baseline

- Node.js 24.22.1+ (or 22.23.4+)
- Bun 1.3+
- PostgreSQL 14+
- Redis for shared caching in multi-instance environments
- Mercur `@mercurjs/core` 2.5.1
- Medusa v2.23.2 (Mercur 2.5.1 peer range is `>=2.22.3 <2.24.0`)

Do not combine the Medusa 2.25.5 B2B Starter with this spike without a deliberate port and compatibility tests.

## Bootstrap

Use the official Mercur basic template:

```bash
bun create mercur-app@latest impex-mercur-poc --template basic
cd impex-mercur-poc
bun run dev
```

Follow the official template's database setup prompts/configuration. Keep local secrets in ignored `.env` files only. Never commit development seed passwords, API keys, JWT secrets, cookie secrets, or provider credentials.

Expected local surfaces:
- Backend API: `http://localhost:9000`
- Operator dashboard: `http://localhost:9000/dashboard`
- Vendor panel: `http://localhost:9000/seller`

## Mandatory first task: fail-closed authorization

Mercur's permission middleware intentionally grants all permissions when the `permissions` module is not configured. The upstream integration tests explicitly verify this behavior.

Before exposing any vendor or operator route:
1. Register an IMPEX-owned `permissions` module implementing `IPermissionResolver`.
2. Resolve grants from the authenticated actor and server-loaded seller membership.
3. Deny by default when a resolver, role, or permission mapping is missing.
4. Never accept role or permission grants from request payloads.
5. Add functional negative tests for all seller roles and cross-seller ID substitution.
6. Add buyer-company membership and RFQ/quote privacy tests before implementing buyer workflows.

## POC implementation order

1. Verify upstream Mercur build, migrations, and integration tests.
2. Implement and test the fail-closed permission resolver.
3. Create two suppliers with multiple members and distinct roles.
4. Create one master product with two independent supplier offers.
5. Add explicit offer unit, price basis, MOQ, packaging, origin/manufacturing evidence, and certifications.
6. Add buyer businesses and memberships.
7. Add RFQ, RFQ items, supplier invitations, private quotes, and quote acceptance.
8. Verify per-seller order splitting and commission/payout behavior.
9. Record compatibility, currency, security, operational, and license findings.

## Exit criteria

- [ ] Compatible versions pinned and reproducible
- [ ] Build and relevant integration tests pass
- [ ] Permission resolver fails closed
- [ ] Cross-seller authorization tests pass
- [ ] Buyer-company and RFQ/quote isolation tests pass
- [ ] Supplier offer comparison preserves currency, unit, price basis, MOQ, and terms
- [ ] Per-seller order group behavior verified
- [ ] Payout/settlement limitations documented
- [ ] No unapproved Enterprise-only dependency
- [ ] Actual development time saved and maintenance cost recorded

## References

- [Mercur fit assessment](../../docs/MERCUR_FIT_ASSESSMENT.md)
- [Commerce POC plan](../../docs/COMMERCE_POC_PLAN.md)
- [Authorization test matrix](../../docs/AUTHORIZATION_TEST_MATRIX.md)
- [Tracking issue](https://github.com/NEXAFAB-git/Trade-platfrom-by-NEXAFAB/issues/1)


## Mandatory CI

GitHub Actions workflow: [Mercur POC CI](../../.github/workflows/mercur-poc-ci.yml).

The workflow runs on pushes to this spike branch, pull requests targeting `main` that change the spike, and manual dispatch. It:

1. Checks out the exact reviewed Mercur commit `34abab32c76c96138820f64a83422624c579122a`.
2. Installs the pinned Bun workspace dependencies.
3. Applies the IMPEX fail-closed middleware patch and its regression tests.
4. Copies the IMPEX permission resolver and role-policy tests into the pinned Mercur test checkout.
5. Builds the Mercur workspace.
6. Runs Mercur's unit suite, including the IMPEX authorization tests.

A green workflow is required before treating this spike as validated. A workflow being configured or queued is not a passing test. The GitHub repository's branch-protection setting for required status checks must also be enabled by a repository administrator; this workflow file alone does not enforce merge blocking.


## Mandatory shared database schema

The physical schema is owned by `main` at
`database/schema/migrations/0001_buyer_business.ts`. The spike carries a
byte-for-byte mirror of that migration and its runner so an isolated spike
checkout can migrate its own database. The mirror is not independently
authored: spike CI diffs both files against `main` and fails on any drift.

Apply the migration to the spike's isolated PostgreSQL database with
`node database/schema/apply.mjs` and its own `DATABASE_URL`. Apply the same
runner to the main database with its separate `DATABASE_URL`.

The buyer-business Medusa models mirror the canonical table and index
definitions. The canonical SQL migration supplies the database-level CHECK
constraints and foreign keys that are not expressed by the current Medusa
model DSL. CI applies the exact canonical migration to two disposable
PostgreSQL databases, compares schema-only dumps and migration checksums, and
verifies the spike mirror is byte-identical to `main`. A schema change is
not accepted until those parity checks pass.
