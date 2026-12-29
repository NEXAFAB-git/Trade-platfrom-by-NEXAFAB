from __future__ import annotations

import json
import os
import re
import unittest
import uuid
from urllib.parse import urlparse, parse_qs

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE", "false")
import django
django.setup()

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import connection
from django.test import Client
from django.core.management import call_command
from io import StringIO

from .security import hash_secret


class AuthenticationFlowTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.email = f"auth-{uuid.uuid4().hex}@example.test"
        ip_bits = uuid.uuid4().int
        self.ip = f"10.{(ip_bits >> 16) & 255}.{(ip_bits >> 8) & 255}.{ip_bits & 255}"
        self.password = "Correct-Horse-Battery-Staple-934!"

    def tearDown(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_user WHERE email = %s", [self.email])
            row = cursor.fetchone()
            if row:
                user_id = row[0]
                cursor.execute("DELETE FROM impex_audit_event WHERE actor_user_id = %s", [user_id])
                cursor.execute("DELETE FROM impex_auth_session WHERE user_id = %s", [user_id])
                cursor.execute("DELETE FROM impex_auth_token WHERE user_id = %s", [user_id])
                cursor.execute("DELETE FROM impex_user_credentials WHERE user_id = %s", [user_id])
                cursor.execute("DELETE FROM impex_user WHERE id = %s", [user_id])
            cursor.execute("DELETE FROM impex_email_outbox WHERE recipient = %s", [self.email])
            for action in ("register", "login", "verify-email", "resend-verification", "password-reset-request", "password-reset-confirm"):
                cursor.execute(
                    "DELETE FROM impex_auth_rate_limit WHERE key_hash = %s",
                    [hash_secret(f"{action}:{self.ip}")],
                )

    def post(self, path, payload):
        return self.client.post(
            path, data=json.dumps(payload), content_type="application/json",
            REMOTE_ADDR=self.ip,
        )

    def latest_email_token(self, purpose):
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT payload_ciphertext FROM impex_email_outbox
                   WHERE recipient = %s ORDER BY created_at DESC, id DESC LIMIT 1""",
                [self.email],
            )
            row = cursor.fetchone()
        self.assertIsNotNone(row, "Expected a queued email.")
        cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
        payload = json.loads(cipher.decrypt(bytes(row[0])).decode("utf-8"))
        self.assertNotIn("token", payload, "Raw token must not be a separate plaintext outbox field.")
        match = re.search(r"token=([^\s]+)", payload["body"])
        self.assertIsNotNone(match, "Queued email should contain the one-time link.")
        return match.group(1)

    def register_and_verify(self):
        response = self.post("/api/auth/register", {
            "email": self.email, "password": self.password,
            "first_name": "Test", "last_name": "User",
        })
        self.assertEqual(response.status_code, 202, response.content)
        token = self.latest_email_token("email_verification")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT token_hash FROM impex_auth_token WHERE user_id = (SELECT id FROM impex_user WHERE email=%s)",
                [self.email],
            )
            stored_hashes = [r[0] for r in cursor.fetchall()]
        self.assertIn(hash_secret(token), stored_hashes)
        self.assertNotIn(token, stored_hashes)
        verify = self.post("/api/auth/verify-email", {"token": token})
        self.assertEqual(verify.status_code, 200, verify.content)
        return token

    def test_registration_verification_login_me_logout(self):
        response = self.post("/api/auth/register", {
            "email": self.email.upper(), "password": self.password,
        })
        self.assertEqual(response.status_code, 202, response.content)
        with connection.cursor() as cursor:
            cursor.execute("SELECT status, email_verified_at FROM impex_user WHERE email=%s", [self.email])
            status, verified_at = cursor.fetchone()
            cursor.execute("SELECT password_hash FROM impex_user_credentials WHERE user_id=(SELECT id FROM impex_user WHERE email=%s)", [self.email])
            password_hash = cursor.fetchone()[0]
        self.assertEqual(status, "pending")
        self.assertIsNone(verified_at)
        self.assertNotEqual(password_hash, self.password)
        self.assertTrue(password_hash.startswith("argon2$"))

        token = self.latest_email_token("email_verification")
        login_before_verify = self.post("/api/auth/login", {"email": self.email, "password": self.password})
        self.assertEqual(login_before_verify.status_code, 401)
        verified = self.post("/api/auth/verify-email", {"token": token})
        self.assertEqual(verified.status_code, 200)
        self.assertEqual(self.post("/api/auth/verify-email", {"token": token}).status_code, 400)

        login = self.post("/api/auth/login", {"email": self.email, "password": self.password})
        self.assertEqual(login.status_code, 200, login.content)
        self.assertIn(settings.SESSION_COOKIE_NAME, login.cookies)
        self.assertTrue(login.cookies[settings.SESSION_COOKIE_NAME]["httponly"])
        me = self.client.get("/api/auth/me", REMOTE_ADDR=self.ip)
        self.assertEqual(me.status_code, 200, me.content)
        self.assertEqual(me.json()["user"]["email"], self.email)

        logout = self.post("/api/auth/logout", {})
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", REMOTE_ADDR=self.ip).status_code, 401)

    def test_password_reset_is_single_use_and_revokes_sessions(self):
        self.register_and_verify()
        login = self.post("/api/auth/login", {"email": self.email, "password": self.password})
        self.assertEqual(login.status_code, 200)
        reset_request = self.post("/api/auth/password-reset/request", {"email": self.email})
        self.assertEqual(reset_request.status_code, 202)
        token = self.latest_email_token("password_reset")
        new_password = "Another-Strong-Password-948!"
        reset = self.post("/api/auth/password-reset/confirm", {"token": token, "password": new_password})
        self.assertEqual(reset.status_code, 200, reset.content)
        self.assertEqual(self.post("/api/auth/password-reset/confirm", {"token": token, "password": new_password}).status_code, 400)
        self.assertEqual(self.client.get("/api/auth/me", REMOTE_ADDR=self.ip).status_code, 401)
        self.assertEqual(self.post("/api/auth/login", {"email": self.email, "password": self.password}).status_code, 401)
        self.assertEqual(self.post("/api/auth/login", {"email": self.email, "password": new_password}).status_code, 200)

    def test_duplicate_registration_does_not_disclose_account(self):
        first = self.post("/api/auth/register", {"email": self.email, "password": self.password})
        second = self.post("/api/auth/register", {"email": self.email, "password": self.password})
        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 202)
        self.assertEqual(first.json()["detail"], second.json()["detail"])
        self.assertEqual(first.json()["detail"], "If the account is eligible, an email will be sent shortly.")

    def test_email_outbox_worker_delivers_and_marks_message(self):
        response = self.post("/api/auth/register", {
            "email": self.email, "password": self.password,
        })
        self.assertEqual(response.status_code, 202, response.content)
        output = StringIO()
        call_command("process_email_outbox", limit=1, stdout=output)
        with connection.cursor() as cursor:
            cursor.execute("SELECT status, sent_at FROM impex_email_outbox WHERE recipient=%s", [self.email])
            status, sent_at = cursor.fetchone()
        self.assertEqual(status, "sent")
        self.assertIsNotNone(sent_at)

    def test_weak_password_is_rejected(self):
        response = self.post("/api/auth/register", {"email": self.email, "password": "short"})
        self.assertEqual(response.status_code, 400)
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM impex_user WHERE email=%s", [self.email])
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_login_does_not_disclose_pending_account_status(self):
        self.post("/api/auth/register", {"email": self.email, "password": self.password})
        pending = self.post("/api/auth/login", {"email": self.email, "password": self.password})
        unknown = self.post("/api/auth/login", {
            "email": f"missing-{uuid.uuid4().hex}@example.test", "password": self.password,
        })
        self.assertEqual(pending.status_code, 401)
        self.assertEqual(pending.status_code, unknown.status_code)
        self.assertEqual(pending.json()["detail"], unknown.json()["detail"])

    def test_login_rejects_overlong_password_without_hashing_it(self):
        self.register_and_verify()
        response = self.post("/api/auth/login", {
            "email": self.email, "password": "x" * 257,
        })
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Email or password is incorrect.")

    def test_login_rejects_wrong_password(self):
        self.register_and_verify()
        response = self.post("/api/auth/login", {"email": self.email, "password": "wrong-password"})
        self.assertEqual(response.status_code, 401)


    def test_csrf_is_required_for_unsafe_auth_requests(self):
        strict_client = Client(enforce_csrf_checks=True)
        csrf_response = strict_client.get("/api/auth/csrf", REMOTE_ADDR=self.ip)
        self.assertEqual(csrf_response.status_code, 200)
        csrf_token = csrf_response.json()["csrfToken"]

        payload = json.dumps({"email": self.email, "password": self.password})
        denied = strict_client.post(
            "/api/auth/register", data=payload, content_type="application/json",
            REMOTE_ADDR=self.ip,
        )
        self.assertEqual(denied.status_code, 403)

        accepted = strict_client.post(
            "/api/auth/register", data=payload, content_type="application/json",
            REMOTE_ADDR=self.ip, HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(accepted.status_code, 202, accepted.content)

    def test_resending_verification_invalidates_the_previous_token(self):
        response = self.post("/api/auth/register", {
            "email": self.email, "password": self.password,
        })
        self.assertEqual(response.status_code, 202)
        first_token = self.latest_email_token("email_verification")

        resent = self.post("/api/auth/resend-verification", {"email": self.email})
        self.assertEqual(resent.status_code, 202)
        second_token = self.latest_email_token("email_verification")
        self.assertNotEqual(first_token, second_token)

        self.assertEqual(
            self.post("/api/auth/verify-email", {"token": first_token}).status_code, 400,
        )
        self.assertEqual(
            self.post("/api/auth/verify-email", {"token": second_token}).status_code, 200,
        )

    def test_expired_verification_token_is_rejected(self):
        response = self.post("/api/auth/register", {
            "email": self.email, "password": self.password,
        })
        self.assertEqual(response.status_code, 202)
        token = self.latest_email_token("email_verification")
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE impex_auth_token SET created_at = now() - interval '2 seconds', expires_at = now() - interval '1 second' WHERE token_hash = %s",
                [hash_secret(token)],
            )
        rejected = self.post("/api/auth/verify-email", {"token": token})
        self.assertEqual(rejected.status_code, 400)

    def test_expired_session_is_rejected(self):
        self.register_and_verify()
        login = self.post("/api/auth/login", {"email": self.email, "password": self.password})
        self.assertEqual(login.status_code, 200)
        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE impex_auth_session SET created_at = now() - interval '2 seconds', expires_at = now() - interval '1 second'
                   WHERE user_id = (SELECT id FROM impex_user WHERE email = %s)""",
                [self.email],
            )
        me = self.client.get("/api/auth/me", REMOTE_ADDR=self.ip)
        self.assertEqual(me.status_code, 401)

    def test_expired_password_reset_token_is_rejected(self):
        self.register_and_verify()
        self.assertEqual(
            self.post("/api/auth/password-reset/request", {"email": self.email}).status_code, 202,
        )
        token = self.latest_email_token("password_reset")
        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE impex_auth_token
                   SET created_at = now() - interval '2 seconds',
                       expires_at = now() - interval '1 second'
                   WHERE token_hash = %s""",
                [hash_secret(token)],
            )
        response = self.post("/api/auth/password-reset/confirm", {
            "token": token, "password": "Replacement-Password-943!",
        })
        self.assertEqual(response.status_code, 400)

    def test_registration_rate_limit_returns_retry_after(self):
        statuses = []
        for _ in range(6):
            response = self.post("/api/auth/register", {
                "email": self.email, "password": self.password,
            })
            statuses.append(response.status_code)
        self.assertEqual(statuses[:1], [202])
        self.assertEqual(statuses[-1], 429)
        blocked = self.post("/api/auth/register", {
            "email": self.email, "password": self.password,
        })
        self.assertEqual(blocked.status_code, 429)
        self.assertTrue(blocked["Retry-After"].isdigit())


if __name__ == "__main__":
    unittest.main()
