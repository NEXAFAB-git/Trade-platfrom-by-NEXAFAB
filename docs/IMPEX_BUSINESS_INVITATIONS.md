# IMPEX Business Invitations — Step 2

This implementation uses the canonical `impex_buyer_invitation` and
`impex_buyer_membership` tables. It does not create a parallel identity or
membership model.

## Endpoints

All endpoints use the existing authenticated, email-verified IMPEX session
cookie and the existing CSRF middleware.

- `POST /api/auth/businesses/{business_id}/invitations/create`
  JSON: `{"email":"person@example.com","role":"buyer"}`
- `GET /api/auth/businesses/{business_id}/invitations`
- `POST /api/auth/businesses/{business_id}/invitations/{invitation_id}/revoke`
- `POST /api/auth/businesses/{business_id}/invitations/{invitation_id}/resend`
- `POST /api/auth/invitations/status (JSON: `{"token":"..."}`)` (authenticated; returns metadata
  only to the matching verified account)
- `POST /api/auth/invitations/accept`
  JSON: `{"token":"..."}`

Only active business owners and procurement managers can create/list
invitations. Procurement managers cannot invite another procurement manager;
only owners can grant that role. An inviter or owner can revoke an invitation. An inviter or owner can also resend an active pending invitation; resend rotates the token, invalidates the prior link, refreshes expiry, and queues a new encrypted email. Expired, accepted, and revoked invitations cannot be resent; create a new invitation instead.

## Security and consistency

- Tokens are generated with a cryptographically secure random generator; only
  SHA-256 token digests are stored.
- Email payloads are encrypted with the existing Fernet-protected email outbox.
- Invitation creation locks the business row, expires stale invitations, and
  relies on a partial unique index to prevent duplicate pending invitations.
- Acceptance locks the invitation and business rows in one transaction,
  requires the current authenticated account email to match the invited email,
  allocates a member number atomically, creates the membership, consumes the
  invitation, and writes an audit event.
- A consumed, revoked, expired, or otherwise non-pending invitation cannot be
  accepted again. Concurrent acceptance serializes on the invitation row.
- The invitation TTL defaults to seven days and can be overridden with
  `BUSINESS_INVITATION_TTL_SECONDS`.

The email worker already processes the encrypted outbox. Run
`python manage.py process_email_outbox` from the existing worker/scheduler
deployment to deliver invitation emails.


The API is protected by the canonical business membership resolver (`invitations.create` and `invitations.revoke`). Membership status is rechecked for every operation; a valid login session alone does not grant business access. The legacy `/api/business/invitations/` endpoints remain available for create, accept and revoke while the authenticated business-scoped routes expose list, status and resend operations.
