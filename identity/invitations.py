from __future__ import annotations

import json
import secrets
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .security import (
    RateLimitExceeded, audit_event, current_session, enforce_rate_limit,
    hash_secret, normalize_email,
)


ALLOWED_INVITATION_ROLES = {"procurement_manager", "buyer", "finance", "viewer"}
ROLE_RANK = {"owner": 3, "procurement_manager": 2, "buyer": 1, "finance": 1, "viewer": 0}


def _body(request):
    if request.content_type != "application/json":
        raise ValueError("Content-Type must be application/json.")
    if len(request.body) > 32 * 1024:
        raise ValueError("Request body is too large.")
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Request body must be valid JSON.")
    if not isinstance(payload, dict):
        raise ValueError("JSON body must be an object.")
    return payload


def _error(message, status):
    return JsonResponse({"detail": message}, status=status)


def _authenticated(request):
    return current_session(request)


def _business_actor(business_id, actor_id, lock_business=False):
    # Delegate all membership and business-state checks to the canonical
    # authorization resolver introduced on main.
    from .authorization import resolve_business_access
    context, status = resolve_business_access(
        {"id": actor_id}, business_id, lock=lock_business
    )
    if status != 200 or not context:
        return None, None
    return (context["business_id"], context["business_status"]), context["role"]


def _invitation_audit(actor_id, business_id, action, invitation_id, request):
    with connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO impex_audit_event
               (id, actor_user_id, business_id, action, target_type, target_id,
                ip_address, metadata)
               VALUES (%s, %s, %s, %s, 'business_invitation', %s, %s, %s::jsonb)""",
            [
                str(uuid.uuid4()), actor_id, business_id, action, invitation_id,
                request.META.get("REMOTE_ADDR"),
                json.dumps({"user_agent": request.META.get("HTTP_USER_AGENT", "")[:500]}),
            ],
        )


def _expire_invitation(invitation_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """UPDATE impex_buyer_invitation
               SET status = 'expired', updated_at = now()
               WHERE id = %s AND status = 'pending'""",
            [invitation_id],
        )


@require_POST
def create_invitation(request, business_id=None):
    session = _authenticated(request)
    if not session:
        return _error("Authentication required.", 401)
    try:
        enforce_rate_limit("business-invitation-create", request, limit=20, window_seconds=900)
        payload = _body(request)
        business_id = business_id or payload.get("business_id")
        if not isinstance(business_id, str) or not business_id.strip() or len(business_id) > 128:
            return _error("A valid business_id is required.", 400)
        business_id = business_id.strip()
        email = normalize_email(payload.get("email", ""))
        role = payload.get("role", "buyer")
        if not isinstance(role, str) or role not in ALLOWED_INVITATION_ROLES:
            return _error("The requested invitation role is not allowed.", 400)

        invitation_id = str(uuid.uuid4())
        raw_token = secrets.token_urlsafe(32)
        if not settings.IMPEX_EMAIL_ENCRYPTION_KEY:
            return _error("Invitation email is not configured.", 503)
        ttl = settings.BUSINESS_INVITATION_TTL_SECONDS
        if ttl <= 0:
            return _error("Invitation expiry is not configured correctly.", 503)
        with transaction.atomic():
            business, actor_role = _business_actor(business_id, session["id"], lock_business=True)
            if not business or actor_role not in {"owner", "procurement_manager"}:
                return _error("Business invitation permission denied.", 403)
            if actor_role != "owner" and role == "procurement_manager":
                return _error("Only a business owner may invite a procurement manager.", 403)

            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE impex_buyer_invitation
                       SET status = 'expired', updated_at = now()
                       WHERE business_id = %s AND status = 'pending'
                         AND expires_at <= now()
                       RETURNING id""",
                    [business_id],
                )
                for (expired_id,) in cursor.fetchall():
                    _invitation_audit(session["id"], business_id,
                                      "business.invitation_expired", expired_id, request)
                cursor.execute(
                    """SELECT 1 FROM impex_user u
                       JOIN impex_buyer_membership m ON m.actor_id = u.id
                       WHERE lower(u.email) = %s AND m.business_id = %s
                         AND m.status = 'active' AND m.deleted_at IS NULL
                         AND u.deleted_at IS NULL LIMIT 1""",
                    [email, business_id],
                )
                if cursor.fetchone():
                    return _error("This user is already an active business member.", 409)
                cursor.execute(
                    """SELECT id FROM impex_buyer_invitation
                       WHERE business_id = %s AND lower(email) = %s
                         AND status = 'pending' AND deleted_at IS NULL
                       LIMIT 1""",
                    [business_id, email],
                )
                if cursor.fetchone():
                    return _error("A pending invitation already exists for this email.", 409)
                cursor.execute(
                    """INSERT INTO impex_buyer_invitation
                       (id, business_id, email, role, token_hash, status, expires_at,
                        created_by_actor_id)
                       VALUES (%s, %s, %s, %s, %s, 'pending',
                               now() + (%s * interval '1 second'), %s)
                       RETURNING expires_at""",
                    [invitation_id, business_id, email, role, hash_secret(raw_token), ttl, session["id"]],
                )
                expires_at = cursor.fetchone()[0]
                link = f"{settings.IMPEX_PUBLIC_BASE_URL}/accept-invitation?token={raw_token}"
                subject = "You have been invited to join an IMPEX business"
                body = (
                    f"You have been invited to join a business on IMPEX as {role.replace('_', ' ')}.\n\n"
                    f"Sign in or create an account with {email}, then accept the invitation here:\n\n"
                    f"{link}\n\nThis invitation expires in {max(1, ttl // 3600)} hours. "
                    "If you were not expecting this invitation, you can ignore this email."
                )
                from cryptography.fernet import Fernet
                cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
                encrypted = cipher.encrypt(json.dumps({"subject": subject, "body": body}).encode("utf-8"))
                cursor.execute(
                    """INSERT INTO impex_email_outbox (id, recipient, payload_ciphertext)
                       VALUES (%s, %s, %s)""",
                    [str(uuid.uuid4()), email, encrypted],
                )
            _invitation_audit(session["id"], business_id, "business.invitation_created", invitation_id, request)
        return JsonResponse(
            {"invitation": {"id": invitation_id, "email": email, "role": role,
                            "status": "pending", "expires_at": expires_at.isoformat()},
             "detail": "Invitation created and queued for email delivery."},
            status=201,
        )
    except RateLimitExceeded as exc:
        response = _error("Too many invitation attempts. Please try again later.", 429)
        response["Retry-After"] = str(exc.retry_after)
        return response
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)
    except RuntimeError:
        return _error("Invitation email is not configured.", 503)
    except IntegrityError:
        return _error("A pending invitation already exists for this email.", 409)


@require_GET
def list_invitations(request, business_id):
    session = _authenticated(request)
    if not session:
        return _error("Authentication required.", 401)
    if invitation_id is None:
        try:
            payload = _body(request)
        except ValueError as exc:
            return _error(str(exc), 400)
        invitation_id = payload.get("invitation_id")
        if not isinstance(invitation_id, str) or not invitation_id.strip() or len(invitation_id) > 128:
            return _error("A valid invitation_id is required.", 400)
        with connection.cursor() as cursor:
            cursor.execute("SELECT business_id FROM impex_buyer_invitation WHERE id = %s AND deleted_at IS NULL", [invitation_id])
            located = cursor.fetchone()
        if not located:
            return _error("Invitation not found.", 404)
        business_id = located[0]
    with transaction.atomic():
        business, actor_role = _business_actor(business_id, session["id"], lock_business=True)
        if not business or actor_role not in {"owner", "procurement_manager"}:
            return _error("Business invitation permission denied.", 403)
        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE impex_buyer_invitation
                   SET status = 'expired', updated_at = now()
                   WHERE business_id = %s AND status = 'pending' AND expires_at <= now()
                   RETURNING id""",
                [business_id],
            )
            for (expired_id,) in cursor.fetchall():
                _invitation_audit(session["id"], business_id,
                                  "business.invitation_expired", expired_id, request)
            cursor.execute(
                """SELECT id, email, role, status, expires_at, created_at,
                          accepted_at, revoked_at, created_by_actor_id
                   FROM impex_buyer_invitation
                   WHERE business_id = %s AND deleted_at IS NULL
                   ORDER BY created_at DESC LIMIT 100""",
                [business_id],
            )
            rows = cursor.fetchall()
    return JsonResponse({"invitations": [
        {"id": r[0], "email": r[1], "role": r[2], "status": r[3],
         "expires_at": r[4].isoformat(), "created_at": r[5].isoformat(),
         "accepted_at": r[6].isoformat() if r[6] else None,
         "revoked_at": r[7].isoformat() if r[7] else None,
         "created_by": r[8]} for r in rows
    ]})


@require_POST
def accept_invitation(request):
    session = _authenticated(request)
    if not session:
        return _error("Authentication required.", 401)
    try:
        enforce_rate_limit("business-invitation-accept", request, limit=10, window_seconds=900)
        payload = _body(request)
        raw_token = payload.get("token")
        if not isinstance(raw_token, str) or not raw_token.strip() or len(raw_token) > 256:
            return _error("Invitation is invalid, expired, or unavailable.", 400)
        token_hash = hash_secret(raw_token.strip())
        with transaction.atomic():
            # Acquire row locks in a consistent order: business, then invitation.
            # Creation and revocation follow the same order, preventing deadlocks.
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT business_id FROM impex_buyer_invitation
                       WHERE token_hash = %s AND deleted_at IS NULL""",
                    [token_hash],
                )
                locator = cursor.fetchone()
                if not locator:
                    return _error("Invitation is invalid, expired, or unavailable.", 400)
                business_id = locator[0]
                cursor.execute(
                    """SELECT status FROM impex_buyer_business
                       WHERE id = %s AND deleted_at IS NULL FOR UPDATE""",
                    [business_id],
                )
                business_row = cursor.fetchone()
                if not business_row:
                    return _error("Invitation is invalid, expired, or unavailable.", 400)
                business_status = business_row[0]
                cursor.execute(
                    """SELECT id, email, role, status, expires_at
                       FROM impex_buyer_invitation
                       WHERE token_hash = %s AND business_id = %s AND deleted_at IS NULL
                       FOR UPDATE""",
                    [token_hash, business_id],
                )
                row = cursor.fetchone()
                if not row or row[3] != "pending":
                    return _error("Invitation is invalid, expired, or unavailable.", 400)
                invitation_id, invited_email, role, _, expires_at = row
                if expires_at <= timezone.now():
                    _expire_invitation(invitation_id)
                    _invitation_audit(session["id"], business_id, "business.invitation_expired", invitation_id, request)
                    return _error("Invitation is invalid, expired, or unavailable.", 400)
                if business_status != "active":
                    return _error("This business is not accepting invitations.", 409)
                if invited_email.strip().lower() != session["email"].strip().lower():
                    return _error("Sign in with the email address that received this invitation.", 403)
                cursor.execute(
                    """SELECT 1 FROM impex_buyer_membership
                       WHERE business_id = %s AND actor_id = %s
                         AND status = 'active' AND deleted_at IS NULL LIMIT 1""",
                    [business_id, session["id"]],
                )
                if cursor.fetchone():
                    return _error("You are already an active member of this business.", 409)
                cursor.execute(
                    """INSERT INTO impex_buyer_member_counter (business_id, last_number)
                       VALUES (%s, 1)
                       ON CONFLICT (business_id) DO UPDATE
                         SET last_number = impex_buyer_member_counter.last_number + 1
                       RETURNING last_number""",
                    [business_id],
                )
                member_number = f"MEM-{cursor.fetchone()[0]:06d}"
                membership_id = str(uuid.uuid4())
                cursor.execute(
                    """INSERT INTO impex_buyer_membership
                       (id, business_id, actor_id, role, status, member_number)
                       VALUES (%s, %s, %s, %s, 'active', %s)""",
                    [membership_id, business_id, session["id"], role, member_number],
                )
                cursor.execute(
                    """UPDATE impex_buyer_invitation
                       SET status = 'accepted', accepted_by_actor_id = %s,
                           accepted_at = now(), updated_at = now()
                       WHERE id = %s AND status = 'pending'""",
                    [session["id"], invitation_id],
                )
                if cursor.rowcount != 1:
                    raise IntegrityError("Invitation acceptance lost its row lock.")
            _invitation_audit(session["id"], business_id, "business.invitation_accepted", invitation_id, request)
        return JsonResponse({"detail": "Invitation accepted.", "membership": {
            "id": membership_id, "business_id": business_id, "role": role,
            "member_number": member_number,
        }})
    except RateLimitExceeded as exc:
        response = _error("Too many invitation attempts. Please try again later.", 429)
        response["Retry-After"] = str(exc.retry_after)
        return response
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)


@require_POST
def revoke_invitation(request, business_id=None, invitation_id=None):
    session = _authenticated(request)
    if not session:
        return _error("Authentication required.", 401)
    with transaction.atomic():
        business, actor_role = _business_actor(business_id, session["id"], lock_business=True)
        if not business or actor_role not in {"owner", "procurement_manager"}:
            return _error("Business invitation permission denied.", 403)
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT status, expires_at, created_by_actor_id
                   FROM impex_buyer_invitation
                   WHERE id = %s AND business_id = %s AND deleted_at IS NULL
                   FOR UPDATE""",
                [invitation_id, business_id],
            )
            row = cursor.fetchone()
            if not row:
                return _error("Invitation not found.", 404)
            status, expires_at, created_by = row
            if status != "pending":
                return _error("Only pending invitations can be revoked.", 409)
            if expires_at <= timezone.now():
                _expire_invitation(invitation_id)
                _invitation_audit(session["id"], business_id, "business.invitation_expired", invitation_id, request)
                return _error("Expired invitations cannot be revoked.", 409)
            if actor_role != "owner" and created_by != session["id"]:
                return _error("Only the inviter or a business owner may revoke this invitation.", 403)
            cursor.execute(
                """UPDATE impex_buyer_invitation
                   SET status = 'revoked', revoked_at = now(), updated_at = now()
                   WHERE id = %s AND status = 'pending'""",
                [invitation_id],
            )
        _invitation_audit(session["id"], business_id, "business.invitation_revoked", invitation_id, request)
    return JsonResponse({"detail": "Invitation revoked.", "invitation_id": invitation_id})


@require_POST
def invitation_status(request):
    """Return safe metadata without putting invitation tokens in URL logs."""
    session = _authenticated(request)
    if not session:
        return _error("Authentication required.", 401)
    try:
        enforce_rate_limit("business-invitation-status", request, limit=20, window_seconds=900)
        token = _body(request).get("token", "")
    except RateLimitExceeded as exc:
        response = _error("Too many invitation attempts. Please try again later.", 429)
        response["Retry-After"] = str(exc.retry_after)
        return response
    except ValueError as exc:
        return _error(str(exc), 400)
    if not isinstance(token, str) or not token or len(token) > 256:
        return _error("Invitation is invalid, expired, or unavailable.", 400)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT i.email, i.role, i.status, i.expires_at, b.name, b.status
               FROM impex_buyer_invitation i
               JOIN impex_buyer_business b ON b.id = i.business_id
               WHERE i.token_hash = %s AND i.deleted_at IS NULL""",
            [hash_secret(token)],
        )
        row = cursor.fetchone()
    if not row or row[2] != "pending" or row[3] <= timezone.now() or row[5] != "active":
        return _error("Invitation is invalid, expired, or unavailable.", 400)
    if row[0].lower() != session["email"].lower():
        return _error("Sign in with the email address that received this invitation.", 403)
    return JsonResponse({"invitation": {"email": row[0], "role": row[1], "business_name": row[4],
                                        "expires_at": row[3].isoformat()}})


@require_POST
def resend_invitation(request, business_id, invitation_id):
    """Rotate a pending invitation token and queue a fresh email safely."""
    session = _authenticated(request)
    if not session:
        return _error("Authentication required.", 401)
    try:
        enforce_rate_limit("business-invitation-resend", request, limit=10, window_seconds=900)
        if not settings.IMPEX_EMAIL_ENCRYPTION_KEY:
            return _error("Invitation email is not configured.", 503)
        ttl = settings.BUSINESS_INVITATION_TTL_SECONDS
        if ttl <= 0:
            return _error("Invitation expiry is not configured correctly.", 503)
        raw_token = secrets.token_urlsafe(32)
        with transaction.atomic():
            business, actor_role = _business_actor(business_id, session["id"], lock_business=True)
            if not business or actor_role not in {"owner", "procurement_manager"}:
                return _error("Business invitation permission denied.", 403)
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT email, role, status, expires_at, created_by_actor_id
                       FROM impex_buyer_invitation
                       WHERE id = %s AND business_id = %s AND deleted_at IS NULL
                       FOR UPDATE""",
                    [invitation_id, business_id],
                )
                row = cursor.fetchone()
                if not row:
                    return _error("Invitation not found.", 404)
                email, role, status, expires_at, created_by = row
                if status != "pending" or expires_at <= timezone.now():
                    if status == "pending":
                        _expire_invitation(invitation_id)
                        _invitation_audit(session["id"], business_id,
                                          "business.invitation_expired", invitation_id, request)
                    return _error("Only an active pending invitation can be resent.", 409)
                if actor_role != "owner" and created_by != session["id"]:
                    return _error("Only the inviter or a business owner may resend this invitation.", 403)
                cursor.execute(
                    """UPDATE impex_buyer_invitation
                       SET token_hash = %s,
                           expires_at = now() + (%s * interval '1 second'),
                           updated_at = now()
                       WHERE id = %s AND status = 'pending'""",
                    [hash_secret(raw_token), ttl, invitation_id],
                )
                link = f"{settings.IMPEX_PUBLIC_BASE_URL}/accept-invitation?token={raw_token}"
                subject = "Reminder: your IMPEX business invitation"
                body = (
                    f"You have been invited to join a business on IMPEX as {role.replace('_', ' ')}.\\n\\n"
                    f"Sign in or create an account with {email}, then accept the invitation here:\\n\\n"
                    f"{link}\\n\\nThis invitation expires in {max(1, ttl // 3600)} hours. "
                    "Any previously issued invitation link is no longer valid."
                )
                from cryptography.fernet import Fernet
                cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
                encrypted = cipher.encrypt(json.dumps({"subject": subject, "body": body}).encode("utf-8"))
                cursor.execute(
                    """INSERT INTO impex_email_outbox (id, recipient, payload_ciphertext)
                       VALUES (%s, %s, %s)""",
                    [str(uuid.uuid4()), email, encrypted],
                )
            _invitation_audit(session["id"], business_id,
                              "business.invitation_resent", invitation_id, request)
        return JsonResponse({"detail": "Invitation resent; the previous link has been invalidated.",
                             "invitation_id": invitation_id})
    except RateLimitExceeded as exc:
        response = _error("Too many invitation attempts. Please try again later.", 429)
        response["Retry-After"] = str(exc.retry_after)
        return response
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)
