# IMPEX User Authentication Foundation

## Identity boundary
- The IMPEX domain account is User; its physical table is impex_user.
- The IMPEX Python identity service owns credential verification, password hashing, email verification, password-reset tokens and session/token lifecycle.
- The User table stores the IMPEX profile and verification state; it must not store plaintext passwords or reusable reset/verification tokens.
- Store a stable identity-provider issuer/subject mapping when OIDC is introduced.
- Saleor customer/staff identities map to the IMPEX identity; Saleor internal IDs are not IMPEX primary keys.

## Initial authentication contract
- Email/password registration and sign-in.
- Email ownership verification before protected business workflows are enabled.
- Modern password hashing.
- Single-use, expiring password-reset tokens stored only as hashes.
- Rate limits for registration, sign-in, verification and reset operations.
- Derive the current user from validated authentication context; never trust client-supplied actor or business IDs.
- Grant business access only through an active business membership.
- Evaluate OIDC as the shared identity mechanism for IMPEX and Saleor before production integration.

## Authorization
- Authentication proves identity; membership and role determine access.
- Resolve business context server-side for every private request.
- Apply ownership filters in database queries, not only after fetching records.
- Recheck membership on sensitive operations and apply the defined revocation policy.
- Saleor App tokens are machine credentials and remain only in server-side Python services.

## Delivery gate
Do not enable public production registration until verification, password-reset delivery, provider webhook verification, durable retry/outbox handling, rate limits, audit events and end-to-end authorization tests pass.
