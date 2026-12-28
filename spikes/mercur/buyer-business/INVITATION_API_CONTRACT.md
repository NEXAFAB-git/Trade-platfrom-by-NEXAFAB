# Buyer-business invitation API contract

Status: Medusa API route implementations and unit tests now live under `apps/api/src/api/impex`. The routes are being validated in CI against the canonical PostgreSQL migrations. Do not treat this as production-ready until CI, real PostgreSQL concurrency/integration tests, transactional outbox/reconciliation, verified Resend webhooks, rate limiting, and deployment configuration are complete.

## Agreed email identity

- Sender: `IMPEX by NEXAFAB <contact@nexafab.pk>`.
- Provider: NEXAFAB-owned Resend account.
- Recipient: the invited member's normalized email address.
- IMPEX owns and monitors the invitation; never send from the invitee's or business's own mailbox.
- Runtime configuration: backend-only `RESEND_API_KEY` and public HTTPS `IMPEX_APP_URL`.
- The ChatGPT Resend connector authorization is not the deployed backend's API key. Configure the key in the deployment secret manager.

## Implemented route surface

- `POST /impex/businesses`: authenticated, verified IMPEX user creates a pending business and its owner membership. Owner actor ID is derived from the authenticated server context.
- `GET /impex/businesses`: returns only businesses connected to the authenticated actor's active memberships.
- `GET /impex/businesses/:business_id/members`: business-scoped member directory; requires owner member-management permission.
- `GET /impex/businesses/:business_id/invitations`: owner-only, business-scoped safe invitation listing.
- `POST /impex/businesses/:business_id/invitations`: owner-only; requires an active business; creates and sends an invitation.
- `DELETE /impex/businesses/:business_id/invitations/:invitation_id`: owner-only, revokes only a pending invitation belonging to that business.
- `POST /impex/invitations/accept`: requires a verified authenticated IMPEX user; actor ID and verified email are read from the server-side user record.

Every route uses the authenticated `impex_user` actor. Client-supplied actor IDs, inviter IDs, verified email addresses, and business ownership claims are ignored. A user may be a member of multiple businesses; each request resolves access against the exact (actor_id, business_id) pair.

## Member identity

- Each membership has a globally unique primary key (`id`).
- Each membership also receives a human-readable `member_number` unique only within its business, such as `MEM-000001`.
- The number is allocated through a per-business PostgreSQL counter row inside the same transaction as membership creation.
- Concurrent joins serialize on the counter row; a unique index on `(business_id, member_number)` is the final database invariant.
- The sequence is monotonic per business and is not supplied or chosen by the client.

## Create invitation

- Require an authenticated actor and an active buyer-business context.
- Resolve membership and permissions server-side; only the business owner may invite members in this first version.
- Accept only `procurement_manager`, `buyer`, `finance`, or `viewer`. Owner transfer is a separate controlled workflow.
- Normalize the invited email address.
- Generate a cryptographically random token with at least 256 bits of entropy.
- Store only the SHA-256 token digest; never log or persist the raw token.
- Set a finite expiry (seven days).
- Send the raw token only to the invited email address using the Resend adapter.
- Return success only after the provider accepts the request; provider acceptance is not the same as inbox delivery.
- If synchronous provider submission fails, revoke the pending invitation.

## Accept invitation

- Require a logged-in account with a verified email address.
- Resolve actor ID and verified email from the authenticated server session / identity service. Never trust these fields from the request body.
- Hash the submitted token and look up exactly one pending invitation.
- Require exact normalized email match, pending status, supported role, and `expires_at > now`.
- Consume the invitation with a conditional database update matching its ID, token digest, pending status, and unexpired timestamp.
- Require exactly one affected row. This conditional update is the single-use gate under concurrent requests.
- Create the buyer membership in the same database transaction as invitation consumption. If membership creation fails (including the active-membership unique index), roll back the invitation status change.
- Return a generic invalid/expired/used response so callers cannot enumerate invitation records.

## Database invariants

- `token_hash` is unique.
- At most one active buyer membership exists for each `(business_id, actor_id)`, enforced by a partial unique index.
- Member numbers are unique for each business and allocated atomically by PostgreSQL.
- Invitation token digests are never reusable; accepted and revoked invitations cannot be accepted again.
- The membership role comes from the stored invitation, never from the acceptance request.
- Raw tokens are not stored in normal invitation or audit records.

## Remaining production gates

- A crash between invitation persistence and provider submission still needs durable outbox/reconciliation handling. Any async outbox payload containing a token must be encrypted with a separately managed key and deleted after delivery; never store plaintext tokens in ordinary database rows.
- Resend webhook signature verification and durable delivery-event persistence are not implemented.
- Add rate limiting, security audit events, and resend workflow.
- Run real PostgreSQL concurrency tests proving exactly one of two simultaneous acceptance requests succeeds and proving rollback when membership creation fails.
- Run full HTTP tests against the pinned Medusa runtime, not only mocked route-handler tests.
- Never log raw tokens, full invitation URLs, API keys, or email bodies.
