# IMPEX Membership-Based Authorization

This milestone adds a server-side permission resolver over the canonical
`impex_buyer_membership` table. It does not create a parallel user, business,
or membership model and requires no schema migration.

## Authorization rules

- The authenticated user ID comes only from the validated IMPEX session.
- A business is accessible only when it is active and the user has an active,
  non-deleted membership in that business.
- Membership status is queried on every request. Revocation therefore takes
  effect on the next request without waiting for the login session to expire.
- Role grants are defined in `identity/authorization.py`; clients cannot
  submit or override roles or permissions.
- Unknown roles and missing memberships grant no permissions.
- Private business endpoints return a non-disclosing 404 when the caller is
  not an active member.

## Role grants

| Role | Main grants |
|---|---|
| owner | Business/profile/member administration, invitations, procurement, finance and supplier-catalog management |
| procurement_manager | Business read, member-list read, invitations, procurement and supplier-catalog management |
| buyer | Business read and procurement |
| finance | Business read and finance |
| viewer | Business, procurement and supplier-catalog read-only access |

Role grants are additive only where explicitly listed in the resolver. A role
not listed for a permission is denied by default. Owner-only actions remain
owner-only; procurement managers do not gain business membership administration
or finance access.

## Read endpoints

All endpoints require the existing verified IMPEX session cookie.

- `GET /api/auth/businesses` — the caller's active businesses, roles and
  business-scoped member numbers.
- `GET /api/auth/businesses/{business_id}/permissions` — the caller's
  effective role and permission list for that business.
- `GET /api/auth/businesses/{business_id}/members` — active member roster;
  requires `business.members.read`.

Invitation access now uses the same shared membership resolver, so a valid
login session alone is not sufficient to create, list, resend, revoke or accept
business invitations.

## Verification

The `identity.authorization_tests` suite covers role grant boundaries,
unknown/non-member denial, business-list scoping, member-list restrictions,
unauthenticated requests and immediate membership revocation. The suite runs
alongside authentication and invitation integration tests in PostgreSQL CI.

This is the authorization foundation for protected domain endpoints. Each
future resource operation must still apply its own business ownership/sharing
filter in the database query and check the appropriate permission before a
mutation. Returning a permission list does not replace endpoint enforcement.
