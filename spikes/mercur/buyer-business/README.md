# IMPEX buyer-business module prototype

Status: isolated source prototype on `spike/mercur-poc`. The canonical buyer-business migration has been applied to separate local PostgreSQL 18 databases (`impex_main` and `impex_spike`), and their schema dumps match. Main schema CI passed; the current spike CI has also passed the canonical mirror and PostgreSQL parity steps, while the pinned Mercur build and unit tests are still running. No production database migration, production route, provider credential, or real email delivery has been verified.

## Models

- `BuyerBusiness`: one buyer organization, its display/legal name, country, lifecycle status, and creator actor ID.
- `BuyerMembership`: a user's membership in one buyer business, with a business-scoped role and active/revoked status. A partial unique index enforces at most one active `(business_id, actor_id)` membership.
- `BuyerInvitation`: an email-bound invitation with a hashed-token slot, restricted non-owner role, expiry, status, and acceptance/revocation audit fields. Raw invitation tokens must never be persisted.

The module deliberately stores the Medusa actor ID as a string. It does not create a second authentication system or replace Medusa's identity provider.

## Roles

- `owner`: manage business profile and memberships; manage RFQs and orders; view quotes, shipments, and finance.
- `procurement_manager`: manage RFQs and view quotes, orders, and shipments.
- `buyer`: create RFQs and view quotes, orders, and shipments.
- `finance`: view orders and finance.
- `viewer`: read-only business, quote, order, and shipment access.

These are initial least-privilege defaults for the POC, not a final product permission catalogue.

## Invitation email

All invitations are intended to be sent centrally from `IMPEX by NEXAFAB <contact@nexafab.pk>` using the NEXAFAB-owned Resend account. The adapter is in `src/modules/buyer-business/invitation-email.ts` and requires backend-only `RESEND_API_KEY` and public HTTPS `IMPEX_APP_URL` environment variables. The adapter uses an invitation-specific idempotency key and returns the Resend message ID. It does not log or persist the raw token.

The connected Resend app in ChatGPT is not automatically an API credential for the deployed IMPEX backend. The runtime API key must be configured separately in the deployment secret manager. The domain's sender authentication and actual delivery are not yet verified.

See:
- [Email delivery setup](EMAIL_DELIVERY_SETUP.md)
- [HTTP integration plan](INVITATION_HTTP_INTEGRATION_PLAN.md)
- [Invitation API contract](INVITATION_API_CONTRACT.md)

## Fail-closed rules

- Actor ID and selected business ID are mandatory.
- Exactly one active membership must match both actor ID and business ID.
- Exactly one business record must match the selected business ID.
- Active businesses receive role-based permissions. Pending businesses grant their owner onboarding-only access (`business:read`, `business:edit`, `members:manage`); pending non-owners and suspended/unknown businesses receive no permissions.
- Revoked memberships, unknown roles, missing records, ambiguous records, and cross-business substitutions return no permissions.
- The selected business and role must come from server-authenticated context and database records, never from a client-supplied role.

## Important limitations before production

1. The canonical SQL migration on `main` defines the partial unique index for active `(business_id, actor_id)` membership. The spike model mirrors that index; the database-level foreign keys and CHECK constraints are enforced by the canonical migration.
2. `createBusinessWithOwner` creates the pending business and its owner membership in one Medusa-managed database transaction. Live PostgreSQL rollback/concurrency tests remain required.
3. `createInvitation` generates a 256-bit token, stores only its SHA-256 digest, and returns the raw token once to a trusted caller. `acceptInvitation` checks the verified email and uses a conditional database update plus membership creation in one transaction.
4. The Resend adapter is source code only. It has not yet been connected to a live Medusa route or real provider credentials.
5. HTTP routes must resolve actor ID, verified email, and selected business from trusted server context—not request-body fields. They must enforce owner-only invitation creation and business-scoped list/revoke/resend access.
6. Provider webhooks, verified delivery events, durable retry/outbox handling, and provider delivery audit records remain to be implemented.
7. Local PostgreSQL migration and schema parity have passed. Production migration approval and concurrent invitation-acceptance tests remain required.
8. Define owner transfer, last-owner protection, member removal, and business suspension workflows.

No endpoint should expose this module's generated CRUD methods directly without explicit authorization and field allowlists.


## Database schema ownership

These Medusa models are mappings to the canonical IMPEX tables; they are not
an independent schema definition. The spike's `database/schema` directory
contains a byte-for-byte mirror of the files owned by `main`. Apply the
spike's isolated PostgreSQL database using
`node database/schema/apply.mjs` and its own `DATABASE_URL`. Do not generate
a separate spike-only schema migration. CI verifies the mirror against
`main` and confirms that two databases migrated from it have identical
PostgreSQL schema dumps.
