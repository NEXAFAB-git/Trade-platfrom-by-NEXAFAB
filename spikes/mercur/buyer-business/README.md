# IMPEX buyer-business module prototype

Status: source prototype. Seller/buyer authorization tests passed in pinned Mercur CI run #43's predecessor (run #52094687941). The latest buyer-invitation implementation is being validated in a new pinned Mercur CI run. Database migrations, live PostgreSQL, and HTTP routes remain unvalidated.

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

## Fail-closed rules

- Actor ID and selected business ID are mandatory.
- Exactly one active membership must match both actor ID and business ID.
- Exactly one business record must match the selected business ID.
- Active businesses receive role-based permissions. Pending businesses grant their owner onboarding-only access (`business:read`, `business:edit`, `members:manage`); pending non-owners and suspended/unknown businesses receive no permissions.
- Revoked memberships, unknown roles, missing records, ambiguous records, and cross-business substitutions return no permissions.
- The selected business and role must come from server-authenticated context and database records, never from a client-supplied role.

## Important limitations before production

1. Implemented in the Medusa model: a partial unique index enforces active `(business_id, actor_id)` uniqueness. A generated and applied PostgreSQL migration plus concurrent-write tests are still required.
2. Implemented: `createBusinessWithOwner` creates the pending business and its owner membership in one Medusa-managed database transaction. CI compilation/unit validation is pending; live PostgreSQL rollback/concurrency tests remain required.
3. Invitation model, email/expiry/role policy, and service methods added. `createInvitation` generates a 256-bit token, stores only its SHA-256 digest, and returns the raw token once to a trusted caller. `acceptInvitation` checks the verified email and uses a conditional database update plus membership creation in one transaction. The HTTP caller must supply actor ID and verified email from authenticated server context—not request-body identity. Concurrent PostgreSQL acceptance tests and HTTP routes remain required.
4. Add HTTP routes that resolve the actor and selected business from trusted server context.
5. Add buyer-side IDOR tests for every business, RFQ, quote, message, order, and shipment endpoint.
6. Add PostgreSQL migration and integration tests, including concurrent membership creation/revocation.
7. Define owner transfer, last-owner protection, member removal, and business suspension workflows.

No endpoint should expose this module's generated CRUD methods directly without explicit authorization and field allowlists.
