from __future__ import annotations

import json
import os
import unittest
import uuid

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE", "false")
import django
django.setup()

from django.conf import settings
from django.db import connection
from django.test import Client
from .security import create_session


class BusinessAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.ip = f"198.51.100.{(uuid.uuid4().int % 200) + 1}"
        self.business_id = str(uuid.uuid4())
        self.other_business_id = str(uuid.uuid4())
        self.users = {}
        self.clients = {}
        for role in ("owner", "procurement_manager", "buyer", "finance", "viewer", "outsider"):
            user_id = str(uuid.uuid4())
            email = f"{role}-{uuid.uuid4().hex}@example.test"
            self.users[role] = (user_id, email)
        with connection.cursor() as cursor:
            for user_id, email in self.users.values():
                cursor.execute(
                    """INSERT INTO impex_user (id, email, status, email_verified_at)
                       VALUES (%s, %s, 'active', now())""",
                    [user_id, email],
                )
            cursor.execute(
                """INSERT INTO impex_buyer_business
                   (id, name, country_code, status, created_by_actor_id)
                   VALUES (%s, 'Authorization Test Business', 'PK', 'active', %s),
                          (%s, 'Private Other Business', 'PK', 'active', %s)""",
                [self.business_id, self.users["owner"][0],
                 self.other_business_id, self.users["outsider"][0]],
            )
            for i, role in enumerate(("owner", "procurement_manager", "buyer", "finance", "viewer"), 1):
                cursor.execute(
                    """INSERT INTO impex_buyer_membership
                       (id, business_id, actor_id, role, status, member_number)
                       VALUES (%s, %s, %s, %s, 'active', %s)""",
                    [str(uuid.uuid4()), self.business_id, self.users[role][0],
                     role, f"MEM-{i:06d}"],
                )
            cursor.execute(
                """INSERT INTO impex_buyer_membership
                   (id, business_id, actor_id, role, status, member_number)
                   VALUES (%s, %s, %s, 'owner', 'active', 'MEM-000001')""",
                [str(uuid.uuid4()), self.other_business_id, self.users["outsider"][0]],
            )
        for role, (user_id, _) in self.users.items():
            client = Client()
            raw = create_session(user_id, type("Request", (), {"META": {
                "HTTP_USER_AGENT": "IMPEX authorization tests", "REMOTE_ADDR": self.ip
            }})())
            client.cookies[settings.SESSION_COOKIE_NAME] = raw
            self.clients[role] = client

    def tearDown(self):
        ids = [item[0] for item in self.users.values()]
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM impex_audit_event WHERE business_id IN (%s, %s) OR actor_user_id = ANY(%s)",
                [self.business_id, self.other_business_id, ids],
            )
            cursor.execute("DELETE FROM impex_buyer_invitation WHERE business_id IN (%s, %s)",
                           [self.business_id, self.other_business_id])
            cursor.execute("DELETE FROM impex_buyer_membership WHERE business_id IN (%s, %s)",
                           [self.business_id, self.other_business_id])
            cursor.execute("DELETE FROM impex_buyer_member_counter WHERE business_id IN (%s, %s)",
                           [self.business_id, self.other_business_id])
            cursor.execute("DELETE FROM impex_buyer_business WHERE id IN (%s, %s)",
                           [self.business_id, self.other_business_id])
            cursor.execute("DELETE FROM impex_auth_session WHERE user_id = ANY(%s)", [ids])
            cursor.execute("DELETE FROM impex_user WHERE id = ANY(%s)", [ids])

    def _get(self, role, path):
        return self.clients[role].get(path, REMOTE_ADDR=self.ip)

    def test_role_permissions_are_explicit_and_fail_closed(self):
        expected = {
            "owner": {"business.profile.manage", "business.members.manage", "finance.manage"},
            "procurement_manager": {"business.invitations.manage", "procurement.manage"},
            "buyer": {"procurement.manage"},
            "finance": {"finance.manage"},
            "viewer": {"business.read", "procurement.read"},
        }
        for role, required in expected.items():
            response = self._get(role, f"/api/auth/businesses/{self.business_id}/permissions")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertTrue(required.issubset(set(response.json()["permissions"])))
        self.assertEqual(self._get("outsider", f"/api/auth/businesses/{self.business_id}/permissions").status_code, 404)

    def test_business_list_contains_only_active_memberships(self):
        response = self._get("buyer", "/api/auth/businesses")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()["businesses"]], [self.business_id])
        self.assertEqual(response.json()["businesses"][0]["role"], "buyer")

    def test_member_list_is_role_gated_and_business_scoped(self):
        self.assertEqual(self._get("owner", f"/api/auth/businesses/{self.business_id}/members").status_code, 200)
        denied = self._get("viewer", f"/api/auth/businesses/{self.business_id}/members")
        self.assertEqual(denied.status_code, 403)
        hidden = self._get("outsider", f"/api/auth/businesses/{self.business_id}/members")
        self.assertEqual(hidden.status_code, 404)

    def test_revoked_membership_loses_access_without_relogin(self):
        buyer_id = self.users["buyer"][0]
        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE impex_buyer_membership SET status='revoked', updated_at=now()
                   WHERE business_id=%s AND actor_id=%s""",
                [self.business_id, buyer_id],
            )
        self.assertEqual(self._get("buyer", f"/api/auth/businesses/{self.business_id}/permissions").status_code, 404)
        self.assertEqual(self._get("buyer", "/api/auth/businesses").json()["businesses"], [])

    def test_unauthenticated_business_access_is_rejected(self):
        self.assertEqual(Client().get("/api/auth/businesses").status_code, 401)
        self.assertEqual(Client().get(f"/api/auth/businesses/{self.business_id}/permissions").status_code, 401)


if __name__ == "__main__":
    unittest.main()
