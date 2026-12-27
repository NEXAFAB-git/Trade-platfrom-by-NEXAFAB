# Buyer invitation HTTP integration plan

Status: route contract only. The repository has no deployable Medusa `apps/api` or route tree to receive these handlers. Do not treat these proposed routes as live endpoints.

## Routes

### `POST /buyer/businesses/:business_id/invitations`

- Authenticated Medusa request.
- Resolve actor ID from the authenticated request/session, never from the JSON body.
- Resolve the selected business context from trusted server-side context; do not accept a client-supplied business ID as authorization evidence.
- Load the business membership and require exactly one active `owner` membership.
- Accept only `email` and one of `procurement_manager | buyer | finance | viewer`.
- Call the buyer-business module's `createInvitation`.
- Resolve the business display name from the database.
- Send via `sendBuyerInvitationEmail`.
- Persist delivery outcome/provider message ID in a dedicated audit/delivery record.
- Return 201 only after the provider accepts the email request. Do not claim delivered until a verified provider event confirms delivery.
- If sending fails, revoke the pending invitation and return a non-success response.

### `POST /buyer/invitations/accept`

- Require an authenticated user with a verified email.
- Read only the invitation token from the request body.
- Derive actor ID and verified email from trusted identity middleware/session.
- Call `acceptInvitation`; do not accept actor ID, email, business ID, or role from the request body.
- Return a generic invalid/expired/already-used response for all failed token checks.
- Membership insertion and invitation consumption must remain in one database transaction.

### `GET /buyer/businesses/:business_id/invitations`

- Owner-only.
- Return a safe allowlist: invitation ID, recipient email, role, status, expiry, sent/provider status, created timestamp, accepted timestamp, revoked timestamp.
- Never return token hashes or raw tokens.

### `DELETE /buyer/businesses/:business_id/invitations/:invitation_id`

- Owner-only and business-scoped.
- Revoke only a pending invitation belonging to the selected business.
- Idempotent response; accepted invitations cannot be revoked as pending invitations.

### `POST /buyer/businesses/:business_id/invitations/:invitation_id/resend`

- Owner-only and business-scoped.
- Revoke the prior pending token and issue a fresh random token and expiry.
- Use a fresh idempotency key for the new delivery generation.
- Rate-limit resend and audit the outcome.

## Required middleware and tests

- Use Medusa's `AuthenticatedMedusaRequest` and `MedusaResponse` route conventions.
- Register each route with an explicit permission requirement; never rely on Mercur's permissive fallback.
- The create route requires the buyer-business owner permission and the selected business context.
- The acceptance route is authenticated but must not require an existing business membership.
- Test unauthenticated access, non-owner access, cross-business IDOR, spoofed actor/email/business/role fields, unverified email, expired/revoked/accepted tokens, provider failure, duplicate submission, resend races, and two simultaneous acceptance requests against PostgreSQL.
- Apply rate limits to create, accept, and resend routes.
- Keep all routes and migrations in the spike until the deployable app's real API structure and middleware contracts are available.
