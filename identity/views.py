from __future__ import annotations

import json
import uuid

from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from django.conf import settings

from .security import (
    RateLimitExceeded, audit_event, clear_session_cookie, create_session,
    create_token, current_session, enforce_rate_limit, hash_secret,
    normalize_email, queue_auth_email, set_session_cookie, DUMMY_PASSWORD_HASH,
    validate_new_password,
)


def _body(request):
    if request.content_type != "application/json":
        raise ValueError("Content-Type must be application/json.")
    if len(request.body) > 64 * 1024:
        raise ValueError("Request body is too large.")
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("Request body must be valid JSON.")
    if not isinstance(data, dict):
        raise ValueError("JSON body must be an object.")
    return data


def _error(message, status):
    return JsonResponse({"detail": message}, status=status)


def _generic_email_response():
    return JsonResponse({"detail": "If the account is eligible, an email will be sent shortly."}, status=202)


def _handle_rate_limit(exc):
    response = _error("Too many attempts. Please try again later.", 429)
    response["Retry-After"] = str(exc.retry_after)
    return response


@require_GET
@ensure_csrf_cookie
def csrf(request):
    return JsonResponse({"csrfToken": get_token(request)})


@require_POST
def register(request):
    try:
        enforce_rate_limit("register", request, limit=5, window_seconds=3600)
        data = _body(request)
        email = normalize_email(data.get("email", ""))
        password = data.get("password", "")
        validate_new_password(password)
        first_name_value = data.get("first_name")
        last_name_value = data.get("last_name")
        if first_name_value is not None and not isinstance(first_name_value, str):
            raise ValueError("first_name must be a string.")
        if last_name_value is not None and not isinstance(last_name_value, str):
            raise ValueError("last_name must be a string.")
        first_name = (first_name_value or "").strip()[:100] or None
        last_name = (last_name_value or "").strip()[:100] or None
        user_id = str(uuid.uuid4())
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO impex_user
                       (id, email, first_name, last_name, status)
                       VALUES (%s, %s, %s, %s, 'pending')""",
                    [user_id, email, first_name, last_name],
                )
                cursor.execute(
                    """INSERT INTO impex_user_credentials (user_id, password_hash)
                       VALUES (%s, %s)""",
                    [user_id, make_password(password)],
                )
            raw_token = create_token(user_id, "email_verification", settings.EMAIL_VERIFICATION_TTL_SECONDS)
            queue_auth_email(email, "email_verification", raw_token)
            audit_event(user_id, "auth.registration_created", "user", user_id, request)
        return JsonResponse(
            {"detail": "Registration received. Verify your email before signing in."},
            status=201,
        )
    except RateLimitExceeded as exc:
        return _handle_rate_limit(exc)
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)
    except IntegrityError:
        # Do not disclose whether an email is already registered.
        return _generic_email_response()
    except RuntimeError:
        return _error("Email delivery is not configured. Registration could not be completed.", 503)


@require_POST
def verify_email(request):
    try:
        enforce_rate_limit("verify-email", request, limit=10, window_seconds=900)
        data = _body(request)
        raw_token = data.get("token")
        if not isinstance(raw_token, str):
            return _error("Verification link is invalid or expired.", 400)
        raw_token = raw_token.strip()
        if not raw_token or len(raw_token) > 256:
            return _error("Verification link is invalid or expired.", 400)
        with transaction.atomic():
            with connection.cursor() as cursor:
                token_hash = hash_secret(raw_token)
                cursor.execute(
                    """SELECT t.user_id
                       FROM impex_auth_token t
                       JOIN impex_user u ON u.id = t.user_id
                       WHERE t.purpose = 'email_verification'
                         AND t.token_hash = %s AND t.consumed_at IS NULL
                         AND t.invalidated_at IS NULL AND t.expires_at > now()
                         AND u.deleted_at IS NULL""",
                    [token_hash],
                )
                candidate = cursor.fetchone()
                if not candidate:
                    return _error("Verification link is invalid or expired.", 400)
                user_id = candidate[0]
                # All token-issuing and token-consuming paths lock user first,
                # then token, avoiding lock-order deadlocks under concurrency.
                cursor.execute(
                    "SELECT status FROM impex_user WHERE id = %s AND deleted_at IS NULL FOR UPDATE",
                    [user_id],
                )
                user_row = cursor.fetchone()
                if not user_row or user_row[0] != "pending":
                    return _error("Verification link is invalid or expired.", 400)
                cursor.execute(
                    """SELECT id FROM impex_auth_token
                       WHERE user_id = %s AND purpose = 'email_verification'
                         AND token_hash = %s AND consumed_at IS NULL
                         AND invalidated_at IS NULL AND expires_at > now()
                       FOR UPDATE""",
                    [user_id, token_hash],
                )
                token_row = cursor.fetchone()
                if not token_row:
                    return _error("Verification link is invalid or expired.", 400)
                token_id = token_row[0]
                cursor.execute(
                    """UPDATE impex_user
                       SET status = 'active', email_verified_at = now(), updated_at = now()
                       WHERE id = %s AND status = 'pending'""",
                    [user_id],
                )
                cursor.execute(
                    "UPDATE impex_auth_token SET consumed_at = now() WHERE id = %s",
                    [token_id],
                )
                cursor.execute(
                    """UPDATE impex_auth_token SET invalidated_at = now()
                       WHERE user_id = %s AND purpose = 'email_verification'
                         AND id <> %s AND consumed_at IS NULL AND invalidated_at IS NULL""",
                    [user_id, token_id],
                )
            audit_event(user_id, "auth.email_verified", "user", user_id, request)
        return JsonResponse({"detail": "Email verified. You can now sign in."})
    except RateLimitExceeded as exc:
        return _handle_rate_limit(exc)
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)


@require_POST
def resend_verification(request):
    try:
        enforce_rate_limit("resend-verification", request, limit=5, window_seconds=900)
        if not settings.IMPEX_EMAIL_ENCRYPTION_KEY:
            return _error("Email delivery is not configured.", 503)
        data = _body(request)
        try:
            email = normalize_email(data.get("email", ""))
        except ValidationError:
            return _generic_email_response()
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT id FROM impex_user
                       WHERE email = %s AND status = 'pending'
                         AND email_verified_at IS NULL AND deleted_at IS NULL
                       FOR UPDATE""",
                    [email],
                )
                row = cursor.fetchone()
            if row:
                raw_token = create_token(row[0], "email_verification", settings.EMAIL_VERIFICATION_TTL_SECONDS)
                queue_auth_email(email, "email_verification", raw_token)
        return _generic_email_response()
    except RateLimitExceeded as exc:
        return _handle_rate_limit(exc)
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)
    except RuntimeError:
        return _error("Email delivery is not configured.", 503)


@require_POST
def login(request):
    try:
        enforce_rate_limit("login", request, limit=10, window_seconds=900)
        data = _body(request)
        try:
            email = normalize_email(data.get("email", ""))
        except ValidationError:
            return _error("Email or password is incorrect.", 401)
        password = data.get("password", "")
        if not isinstance(password, str) or len(password) > 256:
            return _error("Email or password is incorrect.", 401)
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT u.id, u.email, u.first_name, u.last_name, u.status,
                          u.email_verified_at, c.password_hash
                   FROM impex_user u
                   JOIN impex_user_credentials c ON c.user_id = u.id
                   WHERE u.email = %s AND u.deleted_at IS NULL""",
                [email],
            )
            row = cursor.fetchone()
        if not row:
            # Perform an Argon2 verification even for unknown addresses to reduce
            # account-enumeration timing differences.
            check_password(password, DUMMY_PASSWORD_HASH)
            return _error("Email or password is incorrect.", 401)
        if not check_password(password, row[6]):
            return _error("Email or password is incorrect.", 401)
        if row[4] != "active" or row[5] is None:
            # Keep pending-account responses indistinguishable from bad credentials.
            return _error("Email or password is incorrect.", 401)
        raw_session = create_session(row[0], request)
        audit_event(row[0], "auth.login", "user", row[0], request)
        response = JsonResponse({
            "user": {"id": row[0], "email": row[1], "first_name": row[2], "last_name": row[3]},
            "expires_in": settings.AUTH_SESSION_TTL_SECONDS,
        })
        set_session_cookie(response, raw_session)
        return response
    except RateLimitExceeded as exc:
        return _handle_rate_limit(exc)
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)


@require_POST
def logout(request):
    session = current_session(request)
    if session:
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE impex_auth_session SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL",
                [session["session_id"]],
            )
        audit_event(session["id"], "auth.logout", "user", session["id"], request)
    response = JsonResponse({"detail": "Signed out."})
    clear_session_cookie(response)
    return response


@require_GET
def me(request):
    session = current_session(request)
    if not session:
        return _error("Authentication required.", 401)
    return JsonResponse({"user": {
        "id": session["id"], "email": session["email"],
        "first_name": session["first_name"], "last_name": session["last_name"],
    }})


@require_POST
def password_reset_request(request):
    try:
        enforce_rate_limit("password-reset-request", request, limit=5, window_seconds=900)
        if not settings.IMPEX_EMAIL_ENCRYPTION_KEY:
            return _error("Email delivery is not configured.", 503)
        data = _body(request)
        try:
            email = normalize_email(data.get("email", ""))
        except ValidationError:
            return _generic_email_response()
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT id FROM impex_user
                       WHERE email = %s AND status = 'active'
                         AND email_verified_at IS NOT NULL AND deleted_at IS NULL
                       FOR UPDATE""",
                    [email],
                )
                row = cursor.fetchone()
            if row:
                raw_token = create_token(row[0], "password_reset", settings.PASSWORD_RESET_TTL_SECONDS)
                queue_auth_email(email, "password_reset", raw_token)
                audit_event(row[0], "auth.password_reset_requested", "user", row[0], request)
        return _generic_email_response()
    except RateLimitExceeded as exc:
        return _handle_rate_limit(exc)
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)
    except RuntimeError:
        return _error("Email delivery is not configured.", 503)


@require_POST
def password_reset_confirm(request):
    try:
        enforce_rate_limit("password-reset-confirm", request, limit=10, window_seconds=900)
        data = _body(request)
        raw_token = data.get("token")
        password = data.get("password", "")
        if not isinstance(raw_token, str) or not isinstance(password, str):
            return _error("Reset link is invalid or expired.", 400)
        raw_token = raw_token.strip()
        if not raw_token or len(raw_token) > 256:
            return _error("Reset link is invalid or expired.", 400)
        validate_new_password(password)
        with transaction.atomic():
            with connection.cursor() as cursor:
                token_hash = hash_secret(raw_token)
                cursor.execute(
                    """SELECT t.user_id
                       FROM impex_auth_token t
                       JOIN impex_user u ON u.id = t.user_id
                       WHERE t.purpose = 'password_reset'
                         AND t.token_hash = %s AND t.consumed_at IS NULL
                         AND t.invalidated_at IS NULL AND t.expires_at > now()
                         AND u.status = 'active' AND u.email_verified_at IS NOT NULL
                         AND u.deleted_at IS NULL""",
                    [token_hash],
                )
                candidate = cursor.fetchone()
                if not candidate:
                    return _error("Reset link is invalid or expired.", 400)
                user_id = candidate[0]
                # Match the user-then-token lock order used by token issuance.
                cursor.execute(
                    """SELECT id FROM impex_user
                       WHERE id = %s AND status = 'active'
                         AND email_verified_at IS NOT NULL AND deleted_at IS NULL
                       FOR UPDATE""",
                    [user_id],
                )
                if not cursor.fetchone():
                    return _error("Reset link is invalid or expired.", 400)
                cursor.execute(
                    """SELECT id FROM impex_auth_token
                       WHERE user_id = %s AND purpose = 'password_reset'
                         AND token_hash = %s AND consumed_at IS NULL
                         AND invalidated_at IS NULL AND expires_at > now()
                       FOR UPDATE""",
                    [user_id, token_hash],
                )
                token_row = cursor.fetchone()
                if not token_row:
                    return _error("Reset link is invalid or expired.", 400)
                token_id = token_row[0]
                cursor.execute(
                    """UPDATE impex_user_credentials
                       SET password_hash = %s, password_changed_at = now(), updated_at = now()
                       WHERE user_id = %s""",
                    [make_password(password), user_id],
                )
                cursor.execute(
                    "UPDATE impex_auth_token SET consumed_at = now() WHERE id = %s",
                    [token_id],
                )
                cursor.execute(
                    """UPDATE impex_auth_token SET invalidated_at = now()
                       WHERE user_id = %s AND purpose = 'password_reset'
                         AND id <> %s AND consumed_at IS NULL AND invalidated_at IS NULL""",
                    [user_id, token_id],
                )
                cursor.execute(
                    """UPDATE impex_auth_session SET revoked_at = now()
                       WHERE user_id = %s AND revoked_at IS NULL""",
                    [user_id],
                )
            audit_event(user_id, "auth.password_reset_completed", "user", user_id, request)
        return JsonResponse({"detail": "Password updated. Sign in with your new password."})
    except RateLimitExceeded as exc:
        return _handle_rate_limit(exc)
    except (ValueError, ValidationError) as exc:
        return _error(str(exc), 400)
