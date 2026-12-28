# IMPEX Mercur integration and merge-readiness contract

## Objective

This branch is temporary development work for one unified IMPEX application. It is not a second product, a permanent fork, or permission to replace the existing IMPEX architecture wholesale. Every change must be designed so accepted work can be integrated into `main` with a small, reviewable diff.

## Branch contract

1. `main` remains the source of truth for existing IMPEX behavior and interfaces.
2. `spike/mercur-poc` is the integration branch for the commerce foundation and IMPEX-specific extensions.
3. Keep the spike current with `main`. Resolve conflicts on the spike branch as they arise; never defer a large conflict resolution to the final merge.
4. Keep commits narrow and feature-oriented. Avoid broad formatting, renames, or unrelated edits to existing application files.
5. Keep experimental implementation additive and bounded. Do not duplicate existing IMPEX services or change existing contracts merely to fit Mercur.
6. The draft PR is a continuous integration and review surface, not authorization to merge. Do not merge until all gates below are satisfied.

## Architecture boundaries

- **Mercur/Medusa:** marketplace catalog, seller lifecycle, seller offers, commerce orders, and the commerce workflows we explicitly adopt.
- **IMPEX identity and authorization:** buyer-business membership and seller permissions must derive from authenticated server-side actor context and persisted memberships. Client-supplied roles or business identity are never authoritative.
- **RabbitMQ:** remains the IMPEX agent and inter-service messaging backbone. Do not replace it with Redis.
- **Redis:** supports the pinned Mercur/Medusa cache, event bus, workflow engine, and locking needs. Keep these responsibilities distinct from IMPEX RabbitMQ workflows.
- **Trade Intelligence, Landed Cost, and Shipment Management:** remain IMPEX-owned capabilities. Integrate via stable service/API boundaries; do not reimplement them inside the marketplace engine.
- **Database:** PostgreSQL is the persistence layer. Schema changes must be migration-backed and reviewed for compatibility with existing IMPEX data.

## Required development loop

For every feature:

1. Confirm the latest `main` baseline and sync the spike.
2. Define the interface and ownership boundary before implementation.
3. Add the smallest additive implementation possible.
4. Add positive, negative, tenant-isolation, and regression tests.
5. Run pinned Mercur build/tests and the relevant IMPEX checks.
6. Review the diff for unrelated changes, duplicate services, secrets, and contract drift.
7. Keep the PR updated and document remaining runtime or migration gaps.

## Final merge sequence

1. Freeze the feature scope and synchronize the spike with the latest `main`.
2. Pass the full pinned Mercur build, authorization tests, database migration tests, route/IDOR tests, and IMPEX regression suite.
3. Decide the final production paths for accepted modules; move files only where necessary and keep that move mechanical.
4. Add and review the minimal application registration/configuration changes.
5. Verify clean install, upgrade from the current IMPEX schema, rollback strategy, environment configuration, and deployment runbook.
6. Inspect the final PR diff and commit history; remove prototypes, temporary patches, and test-only scaffolding that should not ship.
7. Merge the reviewed PR into `main` only after explicit approval.

## Merge gates (all required)

- [ ] No unexplained divergence from latest `main`; branch is synchronized.
- [ ] No accidental edits to unrelated IMPEX files or existing public contracts.
- [ ] Seller and buyer authorization fail closed, including missing actor, resolver, membership, and business context.
- [ ] Cross-seller and cross-buyer IDOR tests cover every exposed route.
- [ ] Business creation/owner membership is atomic; invitations are expiring, single-use, and race-safe.
- [ ] PostgreSQL migrations, uniqueness constraints, concurrent membership changes, and upgrade path are tested.
- [ ] RFQ/quote privacy, quote acceptance, order splitting, and supplier isolation are verified.
- [ ] Currency, unit, price basis, MOQ, packaging, origin evidence, and certification data are preserved end-to-end.
- [ ] Redis and RabbitMQ responsibilities remain separate and documented.
- [ ] Existing IMPEX authentication, Trade Intelligence, Landed Cost, shipment, and agent workflows pass regression tests.
- [ ] Deployment, secrets, observability, backup/restore, and rollback are documented and tested.
- [ ] Required GitHub status checks and branch protection are enabled by a repository administrator.

## Current validation boundary

A successful CI run against a pinned Mercur source checkout proves only the checks actually run in that workflow. It does not prove that the module is registered in a running IMPEX deployment, that PostgreSQL migrations or HTTP routes work, or that full IMPEX regression tests pass. Those remain explicit gates until exercised.
