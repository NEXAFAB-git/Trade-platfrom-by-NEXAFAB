from __future__ import annotations

import json
import os
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from io import StringIO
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
from django.utils import timezone

from .security import create_session, hash_secret


class BusinessInvitationFlowTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.outbox_start = timezone.now()
        self.ip = f"203.0.113.{(uuid.uuid4().int % 200) + 1}"
        self.owner_id = str(uuid.uuid4())
        self.invitee_id = str(uuid.uuid4())
        self.business_id = str(uuid.uuid4())
        self.owner_email = f"owner-{uuid.uuid4().hex}@example.test"
        self.invitee_email = f"invitee-{uuid.uuid4().hex}@example.test"
        with connection.cursor() as cursor:
            for user_id, email in ((self.owner_id, self.owner_email), (self.invitee_id, self.invitee_email)):
                cursor.execute(
                    """INSERT INTO impex_user (id, email, status, email_verified_at)
                       VALUES (%s, %s, 'active', now())""",
                    [user_id, email],
                )
            cursor.execute(
                """INSERT INTO impex_buyer_business
                   (id, name, country_code, status, created_by_actor_id)
                   VALUES (%s, 'Invitation Test Business', 'PK', 'active', %s)""",
                [self.business_id, self.owner_id],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_membership
                   (id, business_id, actor_id, role, status, member_number)
                   VALUES (%s, %s, %s, 'owner', 'active', 'MEM-000001')""",
                [str(uuid.uuid4()), self.business_id, self.owner_id],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_member_counter (business_id, last_number)
                   VALUES (%s, 1)""",
                [self.business_id],
            )
        self.owner_client = self._client_for(self.owner_id)
        self.invitee_client = self._client_for(self.invitee_id)

    def _client_for(self, user_id):
        client = Client()
        raw = create_session(user_id, type("Request", (), {"META": {
            "HTTP_USER_AGENT": "IMPEX invitation tests", "REMOTE_ADDR": self.ip
        }})())
        client.cookies[settings.SESSION_COOKIE_NAME] = raw
        return client

    def tearDown(self):
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM impex_audit_event WHERE business_id = %s OR actor_user_id IN (%s, %s)",
                           [self.business_id, self.owner_id, self.invitee_id])
            cursor.execute("DELETE FROM impex_buyer_invitation WHERE business_id = %s", [self.business_id])
            cursor.execute("DELETE FROM impex_buyer_membership WHERE business_id = %s", [self.business_id])
            cursor.execute("DELETE FROM impex_buyer_member_counter WHERE business_id = %s", [self.business_id])
            cursor.execute("DELETE FROM impex_buyer_business WHERE id = %s", [self.business_id])
            cursor.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s, %s)", [self.owner_id, self.invitee_id])
            cursor.execute("DELETE FROM impex_user WHERE id IN (%s, %s)", [self.owner_id, self.invitee_id])
            cursor.execute("DELETE FROM impex_email_outbox WHERE created_at >= %s", [self.outbox_start])
            for action in ("business-invitation-create", "business-invitation-accept"):
                for ip in (self.ip, "unknown"):
                    cursor.execute("DELETE FROM impex_auth_rate_limit WHERE key_hash = %s",
                                   [hash_secret(f"{action}:{ip}")])

    def _post(self, client, path, payload):
        return client.post(path, data=json.dumps(payload), content_type="application/json", REMOTE_ADDR=self.ip)

    def _create(self, email=None, role="buyer"):
        return self._post(self.owner_client, f"/api/auth/businesses/{self.business_id}/invitations/create",
                          {"email": email or self.invitee_email, "role": role})

    def _raw_token(self):
        # Match the queued email token to the current DB digest. created_at uses
        # transaction-scoped now(), so timestamp ordering is not a safe selector.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT token_hash FROM impex_buyer_invitation WHERE business_id=%s",
                [self.business_id],
            )
            invitation = cursor.fetchone()
            cursor.execute(
                """SELECT payload_ciphertext FROM impex_email_outbox
                   WHERE recipient = %s ORDER BY created_at DESC""",
                [self.invitee_email],
            )
            rows = cursor.fetchall()
        self.assertIsNotNone(invitation, "Invitation should exist.")
        cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
        for row in rows:
            payload = json.loads(cipher.decrypt(bytes(row[0])).decode("utf-8"))
            match = re.search(r"[?&]token=([A-Za-z0-9_-]+)", payload["body"])
            if match and hash_secret(match.group(1)) == invitation[0]:
                return match.group(1)
        self.fail("No queued invitation email matches the current invitation token.")

    def test_create_queues_encrypted_email_and_hashes_token(self):
        response = self._create()
        self.assertEqual(response.status_code, 201, response.content)
        token = self._raw_token()
        with connection.cursor() as cursor:
            cursor.execute("SELECT token_hash, status FROM impex_buyer_invitation WHERE business_id=%s",
                           [self.business_id])
            stored_hash, status = cursor.fetchone()
        self.assertEqual(stored_hash, hash_secret(token))
        self.assertNotEqual(stored_hash, token)
        self.assertEqual(status, "pending")

    def test_duplicate_pending_invitation_is_rejected(self):
        self.assertEqual(self._create().status_code, 201)
        duplicate = self._create(email=self.invitee_email.upper())
        self.assertEqual(duplicate.status_code, 409)

    def test_acceptance_requires_matching_authenticated_email(self):
        self.assertEqual(self._create().status_code, 201)
        token = self._raw_token()
        other_email_client = self._client_for(self.owner_id)
        response = self._post(other_email_client, "/api/auth/invitations/accept", {"token": token})
        self.assertEqual(response.status_code, 403)
        with connection.cursor() as cursor:
            cursor.execute("SELECT status FROM impex_buyer_invitation WHERE business_id=%s", [self.business_id])
            self.assertEqual(cursor.fetchone()[0], "pending")

    def test_acceptance_creates_membership_and_consumes_invitation_once(self):
        self.assertEqual(self._create(role="buyer").status_code, 201)
        token = self._raw_token()
        accepted = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": token})
        self.assertEqual(accepted.status_code, 200, accepted.content)
        self.assertEqual(accepted.json()["membership"]["member_number"], "MEM-000002")
        replay = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": token})
        self.assertEqual(replay.status_code, 400)
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT i.status, i.accepted_by_actor_id, count(m.id)
                   FROM impex_buyer_invitation i
                   LEFT JOIN impex_buyer_membership m ON m.business_id=i.business_id
                     AND m.actor_id=%s AND m.status='active'
                   WHERE i.business_id=%s GROUP BY i.id""",
                [self.invitee_id, self.business_id],
            )
            status, accepted_by, memberships = cursor.fetchone()
        self.assertEqual(status, "accepted")
        self.assertEqual(accepted_by, self.invitee_id)
        self.assertEqual(memberships, 1)

    def test_expired_invitation_is_rejected_and_marked_expired(self):
        self.assertEqual(self._create().status_code, 201)
        token = self._raw_token()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE impex_buyer_invitation SET expires_at=now()-interval '1 second' WHERE business_id=%s",
                           [self.business_id])
        response = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": token})
        self.assertEqual(response.status_code, 400)
        with connection.cursor() as cursor:
            cursor.execute("SELECT status FROM impex_buyer_invitation WHERE business_id=%s", [self.business_id])
            self.assertEqual(cursor.fetchone()[0], "expired")

    def test_revoked_invitation_cannot_be_accepted(self):
        self.assertEqual(self._create().status_code, 201)
        token = self._raw_token()
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_buyer_invitation WHERE business_id=%s", [self.business_id])
            invitation_id = cursor.fetchone()[0]
        revoked = self._post(self.owner_client,
            f"/api/auth/businesses/{self.business_id}/invitations/{invitation_id}/revoke", {})
        self.assertEqual(revoked.status_code, 200)
        rejected = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": token})
        self.assertEqual(rejected.status_code, 400)

    def test_audit_records_created_accepted_and_revoked_events(self):
        self.assertEqual(self._create().status_code, 201)
        token = self._raw_token()
        self.assertEqual(self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": token}).status_code, 200)
        self.assertEqual(self._create(email=f"other-{uuid.uuid4().hex}@example.test").status_code, 201)
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_buyer_invitation WHERE business_id=%s AND email LIKE 'other-%%'", [self.business_id])
            invitation_id = cursor.fetchone()[0]
        self.assertEqual(self._post(self.owner_client,
            f"/api/auth/businesses/{self.business_id}/invitations/{invitation_id}/revoke", {}).status_code, 200)
        with connection.cursor() as cursor:
            cursor.execute("SELECT action FROM impex_audit_event WHERE business_id=%s ORDER BY occurred_at", [self.business_id])
            actions = [row[0] for row in cursor.fetchall()]
        self.assertIn("business.invitation_created", actions)
        self.assertIn("business.invitation_accepted", actions)
        self.assertIn("business.invitation_revoked", actions)

    def test_non_member_cannot_create_or_revoke(self):
        response = self._post(self.invitee_client,
            f"/api/auth/businesses/{self.business_id}/invitations/create",
            {"email": f"someone-{uuid.uuid4().hex}@example.test", "role": "buyer"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._create().status_code, 201)
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_buyer_invitation WHERE business_id=%s", [self.business_id])
            invitation_id = cursor.fetchone()[0]
        denied = self._post(self.invitee_client,
            f"/api/auth/businesses/{self.business_id}/invitations/{invitation_id}/revoke", {})
        self.assertEqual(denied.status_code, 403)

    def test_membership_is_not_created_for_suspended_business(self):
        self.assertEqual(self._create().status_code, 201)
        token = self._raw_token()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE impex_buyer_business SET status='suspended' WHERE id=%s", [self.business_id])
        response = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": token})
        self.assertEqual(response.status_code, 409)
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM impex_buyer_membership WHERE business_id=%s AND actor_id=%s",
                           [self.business_id, self.invitee_id])
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_pending_invitation_expires_before_duplicate_check(self):
        self.assertEqual(self._create().status_code, 201)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE impex_buyer_invitation SET expires_at=now()-interval '1 second' WHERE business_id=%s",
                           [self.business_id])
        replacement = self._create()
        self.assertEqual(replacement.status_code, 201, replacement.content)

    def test_concurrent_acceptance_creates_exactly_one_membership(self):
        self.assertEqual(self._create().status_code, 201)
        token = self._raw_token()
        clients = [self.invitee_client, self._client_for(self.invitee_id)]
        barrier = Barrier(2)

        def accept(client, remote_ip):
            barrier.wait(timeout=10)
            response = client.post(
                "/api/auth/invitations/accept", data=json.dumps({"token": token}),
                content_type="application/json", REMOTE_ADDR=remote_ip,
            )
            return response.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(
                lambda pair: accept(pair[0], pair[1]),
                [(clients[0], "198.51.100.41"), (clients[1], "198.51.100.42")],
            ))
        self.assertEqual(sorted(statuses), [200, 400])
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT count(*) FROM impex_buyer_membership
                   WHERE business_id=%s AND actor_id=%s AND status='active'""",
                [self.business_id, self.invitee_id],
            )
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_email_outbox_worker_delivers_invitation(self):
        self.assertEqual(self._create().status_code, 201)
        output = StringIO()
        call_command("process_email_outbox", limit=1, stdout=output)
        with connection.cursor() as cursor:
            cursor.execute("SELECT status, sent_at FROM impex_email_outbox WHERE recipient=%s", [self.invitee_email])
            status, sent_at = cursor.fetchone()
        self.assertEqual(status, "sent")
        self.assertIsNotNone(sent_at)


    def test_resend_rotates_token_and_queues_new_encrypted_email(self):
        self.assertEqual(self._create().status_code, 201)
        old_token = self._raw_token()
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_buyer_invitation WHERE business_id=%s", [self.business_id])
            invitation_id = cursor.fetchone()[0]
        resent = self._post(
            self.owner_client,
            f"/api/auth/businesses/{self.business_id}/invitations/{invitation_id}/resend",
            {},
        )
        self.assertEqual(resent.status_code, 200, resent.content)
        new_token = self._raw_token()
        self.assertNotEqual(old_token, new_token)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT payload_ciphertext FROM impex_email_outbox WHERE recipient=%s ORDER BY created_at DESC",
                [self.invitee_email],
            )
            resend_rows = cursor.fetchall()
        cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
        resend_body = ""
        for row in resend_rows:
            payload = json.loads(cipher.decrypt(bytes(row[0])).decode("utf-8"))
            if "Any previously issued invitation link is no longer valid." in payload["body"]:
                resend_body = payload["body"]
                break
        self.assertTrue(resend_body)
        self.assertIn("\n\n", resend_body)
        self.assertNotIn("\\n", resend_body)
        old_link = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": old_token})
        self.assertEqual(old_link.status_code, 400)
        new_link = self._post(self.invitee_client, "/api/auth/invitations/accept", {"token": new_token})
        self.assertEqual(new_link.status_code, 200, new_link.content)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM impex_audit_event WHERE business_id=%s AND action='business.invitation_resent'",
                [self.business_id],
            )
            self.assertEqual(cursor.fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
