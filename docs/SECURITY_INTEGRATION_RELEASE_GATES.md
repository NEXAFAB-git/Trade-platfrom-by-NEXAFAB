# IMPEX security and integration release gates

Last reviewed: 2026-12-28

This checklist is the release gate for integrating the Medusa/Mercur commerce foundation into IMPEX. A green unit/build workflow is not, by itself, production authorization.

## Verified in CI

- [x] Buyer business and invitation route handler tests pass in IMPEX API CI run #104.
- [x] Medusa API production build passes in CI run #104.
- [x] Canonical PostgreSQL migrations apply to a disposable PostgreSQL 16 database in CI run #104.
- [x] Migrated IMPEX schema inspection passes in CI run #104.
- [x] PostgreSQL counter upsert concurrency and business-scoped member-number uniqueness checks pass in CI run #104.
- [x] Pinned Mercur source checkout builds with the fail-closed patch and the IMPEX permission/buyer-business modules; upstream and IMPEX unit tests pass in Mercur POC CI run #103.
- [x] Identity migration rollback refusal and schema-preservation test passes in IMPEX API CI run #104 on this PR branch.

- [x] Main/spike canonical schema parity, migration idempotency and immutability pass in IMPEX Database Schema CI run #14.
- [x] API unit suite: 10 suites and 34 tests pass in IMPEX API CI run #104.

- [ ] Newly added Medusa HTTP integration suite and unverified-identity fail-closed regression are pending CI execution on the current PR head; do not mark HTTP end-to-end coverage complete until this run passes.

## Security and integration gates still open

### Runtime authorization

- [ ] Ship the fail-closed Mercur middleware change in the actual runtime dependency used by `apps/api`. The current POC workflow applies the patch only to an isolated Mercur source checkout; the installed `@mercurjs/core@2.5.1` dependency is not yet replaced by a controlled fork or an accepted upstream release.
- [ ] Boot a pinned IMPEX + Mercur application with PostgreSQL and Redis and exercise vendor/admin routes over HTTP.
- [ ] Prove missing actor context returns 401, missing/disabled permissions resolver returns 503, resolver errors fail closed, and route handlers are never reached.
- [ ] Prove cross-seller seller-ID and member-ID substitution is denied; verify seller pending/suspended/terminated lifecycle rules and every sellerless-route exception.
- [ ] Run buyer HTTP IDOR tests across two businesses for members, invitations, invitation revoke and acceptance.

### Authentication and buyer invitations

- [ ] Run live HTTP registration → email verification → login → password reset → authenticated business creation.
- [ ] Prove unverified identities cannot reach business or invitation routes in the running Medusa middleware.
- [ ] Against PostgreSQL, run two simultaneous acceptance requests for one invitation and prove exactly one succeeds.
- [ ] Force membership creation failure after invitation consumption and prove the transaction rolls back both changes.
- [ ] Test wrong email, expiry, revoked/accepted token, duplicate membership, concurrent revoke/accept and cross-business invitation ID substitution over HTTP.
- [ ] Add and verify a safe resend flow with a fresh token and generation-specific idempotency key.

### Email delivery and abuse controls

- [ ] Add a transactional outbox or equivalent durable delivery/reconciliation workflow. Current synchronous send-and-revoke logic cannot recover a process crash between invitation persistence and provider submission.
- [ ] Verify Resend webhook signatures against the exact raw request body and enforce timestamp tolerance/replay protection.
- [ ] Persist provider delivery, bounce, failure and complaint events idempotently; never mark provider acceptance as delivered.
- [ ] Add distributed rate limits for invitation create, accept and resend.
- [ ] Add security audit events for invitation lifecycle and authorization denials, without recording raw tokens, full invitation URLs, credentials or email bodies.

### Database and operations

- [ ] Validate migration upgrade against a sanitized copy of the current IMPEX schema and representative existing records.
- [ ] Verify backup/restore and rollback procedures in a disposable environment before any production migration.
- [ ] Configure production secrets (independent JWT/cookie secrets, Resend key, HTTPS app origin) through a secret manager; verify CORS allowlists and TLS.
- [ ] Add health checks, structured security logs, alerting for delivery failures and authorization resolver failures, and an operational runbook.
- [ ] Run the full IMPEX regression suite for Trade Intelligence, landed cost, shipments, RFQ/quotes, orders and existing agent workflows.

## Merge and production release rule

The forward-only identity migration rollback protections and their CI regression test are baseline repository safeguards and may be merged independently. Their merge does not authorize production deployment or imply that the remaining gates above have passed. Keep the open runtime authorization, live HTTP authentication/IDOR, invitation concurrency, email/outbox, abuse-control, backup/restore, operations and full-regression gates as blockers for production release. Production deployment additionally requires a reviewed migration plan, backup/restore proof and configured runtime secrets.
