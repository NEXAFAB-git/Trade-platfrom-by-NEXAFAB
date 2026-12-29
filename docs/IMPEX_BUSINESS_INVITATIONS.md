# IMPEX Business Invitations — Step 2

This API milestone builds on IMPEX authentication and the business membership permission resolver. Invitation creation requires the `invitations.create` permission; revocation requires `invitations.revoke`.

All endpoints require a verified, authenticated IMPEX session and CSRF protection.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/business/invitations/create` | Create and email an invitation |
| POST | `/api/business/invitations/accept` | Accept a one-time invitation |
| POST | `/api/business/invitations/revoke` | Revoke a pending invitation |

Create body: `{"business_id":"…","email":"person@example.com","role":"buyer"}`. Allowed roles are `procurement_manager`, `buyer`, `finance`, and `viewer`; owner cannot be granted by invitation. The server resolves the caller's active business membership and role; request-supplied roles or business IDs never grant authority.

Accept body: `{"token":"<one-time token>"}`. The recipient must register, verify their email, and sign in with the exact invited email address. Acceptance creates the membership and allocates its business-scoped member number in the same transaction.

Revoke body: `{"invitation_id":"…"}`. A member with the `invitations.revoke` permission may revoke a pending invitation in that business.

Security: tokens use a cryptographically secure random generator; only SHA-256 hashes are stored. Tokens are single-use, default to a seven-day expiry, and appear in the encrypted email outbox only. Acceptance and revocation lock the invitation row to prevent races. Expired, revoked, replayed, wrong-email, suspended-business, and deleted-business acceptance is rejected. All lifecycle changes are audited and rate-limited. The existing outbox worker handles email delivery.

Configure `BUSINESS_INVITATION_TTL_SECONDS` to change the expiry. Run `python -m unittest identity.tests -v` against a disposable PostgreSQL database after applying the canonical migrations.
