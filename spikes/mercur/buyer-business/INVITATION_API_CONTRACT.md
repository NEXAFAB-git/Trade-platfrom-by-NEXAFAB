# Buyer-business invitation API contract

Status: service/model and Resend provider-adapter prototypes exist in the isolated spike. Proposed route contracts are documented, but there is no deployable Medusa API tree in this repository. Live email delivery, PostgreSQL migration execution, webhook processing, and route authorization are not implemented or verified.

## Agreed email identity

- Sender: `IMPEX by NEXAFAB <contact@nexafab.pk>`.
- Provider: NEXAFAB-owned Resend account.
- Recipient: the invited member's normalized email address.
- IMPEX owns and monitors the invitation; never send from the invitee's or business's own mailbox.
- Runtime configuration: backend-only `RESEND_API_KEY` and public HTTPS `IMPEX_APP_URL`.
- The ChatGPT Resend connector authorization is not the deployed backend's API key. Configure the key in the deployment secret manager.

## Create invitation

Proposed route: `POST /buyer/businesses/:business_id/invitations`

Requirements:
- Require an authenticated actor and an active buyer-business context.
- Resolve membership and permissions server-side; only the business owner may invite members in this first version.
- Ignore any inviter actor ID or business role supplied by the request body. Pass the actor ID and business ID from trusted server context.
- Accept only `procurement_manager`, `buyer`, `finance`, or `viewer`. Owner transfer is a separate controlled workflow.
- Normalize the invited email address.
- Generate a cryptographically random token with at least 256 bits of entropy.
- Store only the SHA-256 token digest; never log or persist the raw token.
- Set a finite expiry (the current service prototype uses seven days).
- Send the raw token only to the invited email address using the Resend adapter.
- Return success only after the provider accepts the request; provider acceptance is not the same as inbox delivery.
- Rate-limit invitation creation and audit inviter, business, recipient, role, provider message ID, and outcome.

## Accept invitation

Proposed route: `POST /buyer/invitations/accept`

Requirements:
- Require a logged-in account with a verified email address.
- Resolve actor ID and verified email from the authenticated server session / identity service. Never trust these fields from the request body.
- Hash the submitted token and look up exactly one pending invitation.
- Require exact normalized email match, pending status, supported role, and `expires_at > now`.
- Consume the invitation with a conditional database update matching its ID, token digest, pending status, and unexpired timestamp.
- Require exactly one affected row. This conditional update is the single-use gate under concurrent requests.
- Create the buyer membership in the same database transaction as invitation consumption. If membership creation fails (including the active-membership unique index), roll back the invitation status change.
- Return a generic invalid/expired/used response so callers cannot enumerate invitation records.

## List, revoke, and resend

- `GET /buyer/businesses/:business_id/invitations`: owner-only; business-scoped; return safe fields only, never token digests or raw tokens.
- `DELETE /buyer/businesses/:business_id/invitations/:invitation_id`: owner-only; revoke only a pending invitation belonging to that business.
- `POST /buyer/businesses/:business_id/invitations/:invitation_id/resend`: owner-only; revoke the prior pending token, issue a fresh token and expiry, and send with a new idempotency generation.

## Database invariants

- `token_hash` is unique.
- At most one active buyer membership exists for each `(business_id, actor_id)`, enforced by a partial unique index.
- Invitation token digests are never reusable; accepted and revoked invitations cannot be accepted again.
- The membership role comes from the stored invitation, never from the acceptance request.
- Raw tokens are not stored in normal invitation or audit records.

## Delivery failure and monitoring

- Do not return success when the provider rejects the request.
- Revoke a pending invitation if synchronous send fails.
- A crash between invitation persistence and provider submission still needs durable outbox/reconciliation handling before production. Any async outbox payload containing a token must be encrypted with a separately managed key and deleted after delivery; never store plaintext tokens in ordinary database rows.
- Record invitation ID, business ID, recipient, role, inviter actor ID, provider message ID, send attempts, and verified delivery events.
- Never log raw tokens, full invitation URLs, API keys, or email bodies.
- Verify Resend webhook signatures before recording delivered/bounced events.

## Required tests before merge

- Valid invitation, matching verified email, and expected role.
- Wrong email, unverified email, malformed token, unknown token, expired token, revoked token, accepted token.
- Owner and unknown role rejected for invitation.
- Two simultaneous accept requests: exactly one succeeds.
- Membership insert failure rolls back invitation consumption.
- Concurrent invitation acceptance and direct membership creation: uniqueness is preserved.
- Non-owner cannot create invitations; cross-business invitation IDs are inaccessible.
- Provider success, provider failure, idempotent retry, missing configuration, and sender identity.
- Rate limiting, webhook signature verification, delivery audit records, and resend races.
- PostgreSQL migration and HTTP route tests against the pinned Mercur runtime.
