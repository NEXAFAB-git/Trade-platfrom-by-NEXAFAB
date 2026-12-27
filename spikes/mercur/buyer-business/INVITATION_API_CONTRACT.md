# Buyer-business invitation API contract

Status: implementation contract for the spike. The module now contains an invitation model, an email/expiry/role policy, and transactional service methods. HTTP routes, mail delivery, PostgreSQL migration execution, and concurrent acceptance tests are not yet implemented.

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
- Deliver the raw token only to the invited email address using the configured email provider.
- Rate-limit invitation creation and audit inviter, business, recipient, role, and outcome.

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

## Database invariants

- `token_hash` is unique.
- At most one active buyer membership exists for each `(business_id, actor_id)`, enforced by a partial unique index.
- Invitation token digests are never reusable; accepted and revoked invitations cannot be accepted again.
- The membership role comes from the stored invitation, never from the acceptance request.

## Required tests before merge

- Valid invitation, matching verified email, and expected role.
- Wrong email, unverified email, malformed token, unknown token, expired token, revoked token, accepted token.
- Owner and unknown role rejected for invitation.
- Two simultaneous accept requests: exactly one succeeds.
- Membership insert failure rolls back invitation consumption.
- Concurrent invitation acceptance and direct membership creation: uniqueness is preserved.
- Non-owner cannot create invitations; cross-business invitation IDs are inaccessible.
- Rate limiting, mail delivery failure behavior, and audit records.
- PostgreSQL migration and HTTP route tests against the pinned Mercur runtime.
