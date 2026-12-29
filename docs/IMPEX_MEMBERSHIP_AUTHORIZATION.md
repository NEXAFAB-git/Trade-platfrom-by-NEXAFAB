# IMPEX Membership-Based Authorization — Step 3

## Authority model

The authenticated IMPEX session identifies the user. A business ID supplied for a request is only a requested scope; it never grants access by itself. The server resolves an active, non-deleted membership for that user and an active, non-deleted business before returning business-scoped data.

The central policy is `identity/authorization.py`. Unknown roles, missing memberships, suspended/deleted businesses, and absent permissions fail closed. Business context is request-scoped; the API does not trust a client-selected role or persist an unvalidated active-business claim in the session.

## Role permission matrix

| Permission | owner | procurement_manager | buyer | finance | viewer |
|---|---:|---:|---:|---:|---:|
| business.read | Yes | Yes | Yes | Yes | Yes |
| members.read | Yes | Yes | Yes | Yes | Yes |
| members.manage | Yes | No | No | No | No |
| invitations.create / invitations.revoke | Yes | Yes | No | No | No |
| procurement.read | Yes | Yes | Yes | No | Yes |
| procurement.write | Yes | Yes | Yes | No | No |
| finance.read | Yes | No | No | Yes | Yes |
| finance.write | Yes | No | No | Yes | No |
| business.settings.manage | Yes | No | No | No | No |

Roles are derived from the database membership row. Request payloads cannot supply or override a role.

## API

All routes require a valid IMPEX session; unsafe methods also require CSRF.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/businesses` | List the caller's active business memberships |
| GET | `/api/businesses/{business_id}/context` | Resolve current role and effective permissions |
| GET | `/api/businesses/{business_id}/members` | List active members (members.read) |
| POST | `/api/businesses/{business_id}/members/{membership_id}/revoke` | Revoke a non-owner membership (owner only) |
| POST | `/api/businesses/{business_id}/members/{membership_id}/role` | Change a non-owner member role (owner only) |

Invitation creation now requires `invitations.create`; revocation requires `invitations.revoke` and is limited to the original inviter or an owner. Acceptance remains bound to the authenticated invited email and creates membership atomically.

## Membership lifecycle

Migration `0007_business_membership_authorization.sql` backfills each existing business creator as its initial owner, preserving existing memberships and advancing the per-business member counter. New business-creation flows must create the owner membership and counter allocation in the same transaction as the business record.

Revocation takes effect on the next request because permissions are resolved from PostgreSQL on every request; existing authentication sessions do not preserve membership authority. Owner memberships cannot be revoked through the member-revocation endpoint. Ownership transfer and last-owner succession are intentionally not exposed by this API. The owner can assign only non-owner roles to existing non-owner memberships; role changes take effect on the next request.

## Security rules

- Query-level membership filtering; no frontend-only authorization.
- No cross-business membership lookup or disclosure.
- Unknown permission/role defaults to deny.
- Owner is never assignable through an invitation.
- Invitation and membership mutations are audited.
- Role changes and owner transfer require explicit future product rules; this API does not silently permit escalation.
