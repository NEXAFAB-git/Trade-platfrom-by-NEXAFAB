from __future__ import annotations

import hashlib
import json
import os
import secrets
import uuid
from datetime import timedelta

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ValidationError
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.hashers import make_password
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.core.validators import validate_email


# A process-local dummy Argon2 hash keeps unknown-account login attempts expensive.
DUMMY_PASSWORD_HASH = make_password(secrets.token_urlsafe(32))


def normalize_email(value: str) -> str:
    if not isinstance(value, str):
        raise ValidationError("A valid email address is required.")
    email = value.strip().lower()
    validate_email(email)
    if len(email) > 254:
        raise ValidationError("Email address is too long.")
    return email


def validate_new_password(password: str) -> None:
    if not isinstance(password, str):
        raise ValidationError("Password must be a string.")
    if len(password) < 12:
        raise ValidationError("Password must contain at least 12 characters.")
    if len(password) > 256:
        raise ValidationError("Password must not exceed 256 characters.")
    validate_password(password)


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_token(user_id: str, purpose: str, ttl_seconds: int) -> str:
    raw = secrets.token_urlsafe(32)
    token_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            """UPDATE impex_auth_token
               SET invalidated_at = now()
               WHERE user_id = %s AND purpose = %s
                 AND consumed_at IS NULL AND invalidated_at IS NULL""",
            [user_id, purpose],
        )
        cursor.execute(
            """INSERT INTO impex_auth_token
               (id, user_id, purpose, token_hash, expires_at)
               VALUES (%s, %s, %s, %s, now() + (%s * interval '1 second'))""",
            [token_id, user_id, purpose, hash_secret(raw), ttl_seconds],
        )
    return raw


def enqueue_email(recipient: str, subject: str, body: str) -> None:
    if not settings.IMPEX_EMAIL_ENCRYPTION_KEY:
        raise RuntimeError("IMPEX_EMAIL_ENCRYPTION_KEY is required to queue authentication email.")
    cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
    payload = cipher.encrypt(json.dumps({"subject": subject, "body": body}).encode("utf-8"))
    with connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO impex_email_outbox
               (id, recipient, payload_ciphertext)
               VALUES (%s, %s, %s)""",
            [str(uuid.uuid4()), recipient, payload],
        )


def queue_auth_email(recipient: str, purpose: str, raw_token: str) -> None:
    if purpose == "email_verification":
        ttl = settings.EMAIL_VERIFICATION_TTL_SECONDS
        subject = "Verify your IMPEX email address"
        route = "/verify-email"
        action = "verify your email address"
    else:
        ttl = settings.PASSWORD_RESET_TTL_SECONDS
        subject = "Reset your IMPEX password"
        route = "/reset-password"
        action = "reset your password"
    link = f"{settings.IMPEX_PUBLIC_BASE_URL}{route}?token={raw_token}"
    body = (
        f"Use this link to {action}:\n\n{link}\n\n"
        f"This link expires in {max(1, ttl // 60)} minutes. "
        "If you did not request this, you can ignore this email."
    )
    enqueue_email(recipient, subject, body)


def audit_event(actor_user_id: str | None, action: str, target_type: str, target_id: str | None, request=None) -> None:
    ip = request.META.get("REMOTE_ADDR") if request else None
    user_agent = request.META.get("HTTP_USER_AGENT", "")[:500] if request else ""
    with connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO impex_audit_event
               (id, actor_user_id, action, target_type, target_id, ip_address, metadata)
               VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)""",
            [str(uuid.uuid4()), actor_user_id, action, target_type, target_id, ip, json.dumps({"user_agent": user_agent})],
        )


def enforce_rate_limit(action: str, request, limit: int = 10, window_seconds: int = 900) -> None:
    ip = request.META.get("REMOTE_ADDR", "unknown")
    key_hash = hash_secret(f"{action}:{ip}")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_auth_rate_limit
                   (key_hash, window_started_at, attempts)
                   VALUES (%s, now(), 1)
                   ON CONFLICT (key_hash) DO UPDATE SET
                     attempts = CASE
                       WHEN impex_auth_rate_limit.window_started_at < now() - (%s * interval '1 second') THEN 1
                       ELSE impex_auth_rate_limit.attempts + 1 END,
                     window_started_at = CASE
                       WHEN impex_auth_rate_limit.window_started_at < now() - (%s * interval '1 second') THEN now()
                       ELSE impex_auth_rate_limit.window_started_at END,
                     blocked_until = CASE
                       WHEN impex_auth_rate_limit.blocked_until > now() THEN impex_auth_rate_limit.blocked_until
                       WHEN impex_auth_rate_limit.window_started_at < now() - (%s * interval '1 second') THEN NULL
                       WHEN impex_auth_rate_limit.attempts + 1 >= %s THEN now() + (%s * interval '1 second')
                       ELSE NULL END,
                     updated_at = now()
                   RETURNING attempts, blocked_until""",
                [key_hash, window_seconds, window_seconds, window_seconds, limit, window_seconds],
            )
            attempts, blocked_until = cursor.fetchone()
    if blocked_until and blocked_until > timezone.now():
        raise RateLimitExceeded(window_seconds)


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        super().__init__("Rate limit exceeded.")
        self.retry_after = retry_after


def create_session(user_id: str, request) -> str:
    raw = secrets.token_urlsafe(32)
    session_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO impex_auth_session
               (id, user_id, token_hash, expires_at, user_agent, ip_address)
               VALUES (%s, %s, %s, now() + (%s * interval '1 second'), %s, %s)""",
            [
                session_id, user_id, hash_secret(raw), settings.AUTH_SESSION_TTL_SECONDS,
                request.META.get("HTTP_USER_AGENT", "")[:500], request.META.get("REMOTE_ADDR"),
            ],
        )
    return raw


def current_session(request):
    raw = request.COOKIES.get(settings.SESSION_COOKIE_NAME)
    if not raw:
        return None
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT u.id, u.email, u.first_name, u.last_name, s.id
               FROM impex_auth_session s
               JOIN impex_user u ON u.id = s.user_id
               WHERE s.token_hash = %s AND s.revoked_at IS NULL
                 AND s.expires_at > now() AND u.status = 'active'
                 AND u.email_verified_at IS NOT NULL AND u.deleted_at IS NULL""",
            [hash_secret(raw)],
        )
        row = cursor.fetchone()
        if not row:
            return None
        user_id, email, first_name, last_name, session_id = row
        cursor.execute(
            """UPDATE impex_auth_session SET last_seen_at = now()
               WHERE id = %s AND last_seen_at < now() - interval '5 minutes'""",
            [session_id],
        )
    return {
        "id": user_id, "email": email, "first_name": first_name,
        "last_name": last_name, "session_id": session_id,
    }


def set_session_cookie(response, raw: str) -> None:
    response.set_cookie(
        settings.SESSION_COOKIE_NAME, raw,
        max_age=settings.AUTH_SESSION_TTL_SECONDS,
        httponly=True, secure=settings.SESSION_COOKIE_SECURE,
        samesite=settings.SESSION_COOKIE_SAMESITE, path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(
        settings.SESSION_COOKIE_NAME, path="/",
        samesite=settings.SESSION_COOKIE_SAMESITE,
    )


def constant_token_match(raw: str, stored_hash: str) -> bool:
    return constant_time_compare(hash_secret(raw), stored_hash)
