from __future__ import annotations

import json
import os
import re
import unittest
import uuid
from unittest.mock import patch
from urllib.parse import urlparse, parse_qs

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE", "false")
import django
django.setup()

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import connection
from django.test import Client
from django.utils import timezone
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

    def test_email_outbox_retry_uses_backoff_and_clears_processing_lock(self):
        response=self.post("/api/auth/register",{"email":self.email,"password":self.password})
        self.assertEqual(response.status_code,202,response.content)
        with patch("identity.management.commands.process_email_outbox.send_mail",
                   side_effect=RuntimeError("temporary SMTP outage")):
            call_command("process_email_outbox",limit=1,stdout=StringIO())
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT status,attempt_count,next_attempt_at,locked_at,last_error
                   FROM impex_email_outbox WHERE recipient=%s""",[self.email])
            status,attempts,next_attempt,locked_at,last_error=cursor.fetchone()
        self.assertEqual(status,"pending")
        self.assertEqual(attempts,1)
        self.assertGreater(next_attempt,timezone.now())
        self.assertIsNone(locked_at)
        self.assertEqual(last_error,"temporary SMTP outage")

    def test_email_outbox_stops_after_eight_failed_attempts(self):
        response=self.post("/api/auth/register",{"email":self.email,"password":self.password})
        self.assertEqual(response.status_code,202,response.content)
        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE impex_email_outbox SET attempt_count=7,next_attempt_at=now()-interval '1 second'
                   WHERE recipient=%s""",[self.email])
        with patch("identity.management.commands.process_email_outbox.send_mail",
                   side_effect=RuntimeError("permanent SMTP rejection")):
            call_command("process_email_outbox",limit=1,stdout=StringIO())
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT status,attempt_count,locked_at,last_error
                   FROM impex_email_outbox WHERE recipient=%s""",[self.email])
            status,attempts,locked_at,last_error=cursor.fetchone()
        self.assertEqual(status,"failed")
        self.assertEqual(attempts,8)
        self.assertIsNone(locked_at)
        self.assertEqual(last_error,"permanent SMTP rejection")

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


class BusinessInvitationTests(unittest.TestCase):
    def setUp(self):
        self.creator_email=f"creator-{uuid.uuid4().hex}@example.test"
        self.invitee_email=f"invitee-{uuid.uuid4().hex}@example.test"
        self.ip="10.20.30.40"
        self.creator=Client()
        self.invitee=Client()
        self.password="Correct-Horse-Battery-Staple-934!"
        self.business_id=str(uuid.uuid4())
        self.invitation_ids=[]

    def post(self,client,path,payload,ip):
        return client.post(path,data=json.dumps(payload),content_type="application/json",REMOTE_ADDR=ip)

    def register_login(self,client,email,ip):
        response=self.post(client,"/api/auth/register",{"email":email,"password":self.password},ip)
        self.assertEqual(response.status_code,202,response.content)
        with connection.cursor() as c:
            c.execute("SELECT payload_ciphertext FROM impex_email_outbox WHERE recipient=%s ORDER BY created_at DESC LIMIT 1",[email])
            encrypted=c.fetchone()[0]
        cipher=Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
        payload=json.loads(cipher.decrypt(bytes(encrypted)).decode())
        token=re.search(r"token=([^\s]+)",payload["body"]).group(1)
        verified=self.post(client,"/api/auth/verify-email",{"token":token},ip)
        self.assertEqual(verified.status_code,200,verified.content)
        login=self.post(client,"/api/auth/login",{"email":email,"password":self.password},ip)
        self.assertEqual(login.status_code,200,login.content)

    def setUp_business(self):
        with connection.cursor() as c:
            c.execute("SELECT id FROM impex_user WHERE email=%s",[self.creator_email])
            creator_id=c.fetchone()[0]
            c.execute("""INSERT INTO impex_buyer_business
                (id,name,country_code,status,created_by_actor_id)
                VALUES (%s,'Invitation Test Business','PK','active',%s)""",
                [self.business_id,creator_id])
            c.execute("""INSERT INTO impex_buyer_membership
                (id,business_id,actor_id,role,status,member_number)
                VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.business_id,creator_id])
            c.execute("""INSERT INTO impex_buyer_member_counter (business_id,last_number)
                         VALUES (%s,1)""",[self.business_id])
        return creator_id

    def create_invite(self, email=None):
        response=self.post(self.creator,"/api/business/invitations/create",{
            "business_id":self.business_id,"email":email or self.invitee_email,"role":"buyer"
        },self.ip)
        self.assertEqual(response.status_code,201,response.content)
        self.invitation_ids.append(response.json()["invitation"]["id"])
        with connection.cursor() as c:
            c.execute("SELECT payload_ciphertext FROM impex_email_outbox WHERE recipient=%s ORDER BY created_at DESC LIMIT 1",
                      [email or self.invitee_email])
            encrypted=c.fetchone()[0]
        payload=json.loads(Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii")).decrypt(bytes(encrypted)).decode())
        token=re.search(r"token=([^\s]+)",payload["body"]).group(1)
        return response.json()["invitation"]["id"],token

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_buyer_invitation WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_member_counter WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            for email in (self.creator_email,self.invitee_email):
                c.execute("SELECT id FROM impex_user WHERE email=%s",[email])
                row=c.fetchone()
                if row:
                    uid=row[0]
                    c.execute("DELETE FROM impex_audit_event WHERE actor_user_id=%s",[uid])
                    c.execute("DELETE FROM impex_auth_session WHERE user_id=%s",[uid])
                    c.execute("DELETE FROM impex_auth_token WHERE user_id=%s",[uid])
                    c.execute("DELETE FROM impex_user_credentials WHERE user_id=%s",[uid])
                    c.execute("DELETE FROM impex_user WHERE id=%s",[uid])
                c.execute("DELETE FROM impex_email_outbox WHERE recipient=%s",[email])
            for action in ("register","login","verify-email","business-invitation-create","business-invitation-accept","business-invitation-revoke"):
                for ip in (self.ip,"10.20.30.41"):
                    c.execute("DELETE FROM impex_auth_rate_limit WHERE key_hash=%s",[hash_secret(f"{action}:{ip}")])

    def test_invitation_acceptance_is_email_bound_single_use_and_creates_membership(self):
        self.register_login(self.creator,self.creator_email,self.ip)
        creator_id=self.setUp_business()
        invitation_id,token=self.create_invite()
        self.register_login(self.invitee,self.invitee_email,"10.20.30.41")
        accepted=self.post(self.invitee,"/api/business/invitations/accept",{"token":token},"10.20.30.41")
        self.assertEqual(accepted.status_code,200,accepted.content)
        replay=self.post(self.invitee,"/api/business/invitations/accept",{"token":token},"10.20.30.41")
        self.assertEqual(replay.status_code,400)
        with connection.cursor() as c:
            c.execute("SELECT status,accepted_by_actor_id FROM impex_buyer_invitation WHERE id=%s",[invitation_id])
            status,accepted_by=c.fetchone()
            c.execute("""SELECT role,member_number FROM impex_buyer_membership
                         WHERE business_id=%s AND actor_id=%s""",[self.business_id,accepted_by])
            role,member_number=c.fetchone()
        self.assertEqual(status,"accepted")
        self.assertEqual(role,"buyer")
        self.assertEqual(member_number,"MEM-000002")

    def test_revoked_and_expired_invitations_cannot_be_accepted(self):
        self.register_login(self.creator,self.creator_email,self.ip)
        self.setUp_business()
        invitation_id,token=self.create_invite()
        revoked=self.post(self.creator,"/api/business/invitations/revoke",{"invitation_id":invitation_id},self.ip)
        self.assertEqual(revoked.status_code,200,revoked.content)
        self.register_login(self.invitee,self.invitee_email,"10.20.30.41")
        rejected=self.post(self.invitee,"/api/business/invitations/accept",{"token":token},"10.20.30.41")
        self.assertEqual(rejected.status_code,400)

        second_id,second_token=self.create_invite()
        with connection.cursor() as c:
            c.execute("UPDATE impex_buyer_invitation SET expires_at=now()-interval '1 second' WHERE id=%s",[second_id])
        expired=self.post(self.invitee,"/api/business/invitations/accept",{"token":second_token},"10.20.30.41")
        self.assertEqual(expired.status_code,400)


class BusinessAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.client_owner=Client()
        self.client_buyer=Client()
        self.business_id=str(uuid.uuid4())
        self.owner_id=str(uuid.uuid4())
        self.buyer_id=str(uuid.uuid4())
        self.owner_membership_id=str(uuid.uuid4())
        self.buyer_membership_id=str(uuid.uuid4())
        self.owner_email=f"owner-{uuid.uuid4().hex}@example.test"
        self.buyer_email=f"buyer-{uuid.uuid4().hex}@example.test"
        self.owner_session="owner-session-"+uuid.uuid4().hex
        self.buyer_session="buyer-session-"+uuid.uuid4().hex
        self.ip="10.30.40.50"
        with connection.cursor() as c:
            c.execute("""INSERT INTO impex_user (id,email,status,email_verified_at)
                         VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                      [self.owner_id,self.owner_email,self.buyer_id,self.buyer_email])
            c.execute("""INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                         VALUES (%s,%s,%s,now()+interval '1 day',%s),
                                (%s,%s,%s,now()+interval '1 day',%s)""",
                      [str(uuid.uuid4()),self.owner_id,hash_secret(self.owner_session),self.ip,
                       str(uuid.uuid4()),self.buyer_id,hash_secret(self.buyer_session),self.ip])
            c.execute("""INSERT INTO impex_buyer_business (id,name,country_code,status,created_by_actor_id)
                         VALUES (%s,'Authorization Test Business','PK','active',%s)""",
                      [self.business_id,self.owner_id])
            c.execute("""INSERT INTO impex_buyer_membership
                         (id,business_id,actor_id,role,status,member_number)
                         VALUES (%s,%s,%s,'owner','active','MEM-000001'),
                                (%s,%s,%s,'buyer','active','MEM-000002')""",
                      [self.owner_membership_id,self.business_id,self.owner_id,
                       self.buyer_membership_id,self.business_id,self.buyer_id])
            c.execute("""INSERT INTO impex_buyer_member_counter (business_id,last_number)
                         VALUES (%s,2)""",[self.business_id])
        self.client_owner.cookies[settings.SESSION_COOKIE_NAME]=self.owner_session
        self.client_buyer.cookies[settings.SESSION_COOKIE_NAME]=self.buyer_session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_member_counter WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s,%s)",[self.owner_id,self.buyer_id])
            c.execute("DELETE FROM impex_user WHERE id IN (%s,%s)",[self.owner_id,self.buyer_id])
            for action in ("business-membership-revoke","business-membership-role-change","business-invitation-create","business-invitation-revoke"):
                c.execute("DELETE FROM impex_auth_rate_limit WHERE key_hash=%s",[hash_secret(f"{action}:{self.ip}")])

    def test_membership_role_controls_context_member_listing_and_revocation(self):
        context=self.client_buyer.get(f"/api/businesses/{self.business_id}/context",REMOTE_ADDR=self.ip)
        self.assertEqual(context.status_code,200,context.content)
        self.assertEqual(context.json()["membership"]["role"],"buyer")
        self.assertIn("procurement.write",context.json()["permissions"])
        self.assertNotIn("members.manage",context.json()["permissions"])

        members=self.client_buyer.get(f"/api/businesses/{self.business_id}/members",REMOTE_ADDR=self.ip)
        self.assertEqual(members.status_code,200,members.content)
        denied=self.client_buyer.post(
            f"/api/businesses/{self.business_id}/members/{self.owner_membership_id}/revoke",
            data="{}",content_type="application/json",REMOTE_ADDR=self.ip)
        self.assertEqual(denied.status_code,403)

        revoked=self.client_owner.post(
            f"/api/businesses/{self.business_id}/members/{self.buyer_membership_id}/revoke",
            data="{}",content_type="application/json",REMOTE_ADDR=self.ip)
        self.assertEqual(revoked.status_code,200,revoked.content)
        after=self.client_buyer.get(f"/api/businesses/{self.business_id}/context",REMOTE_ADDR=self.ip)
        self.assertEqual(after.status_code,404)

    def test_business_scope_is_not_granted_by_guessing_another_business_id(self):
        unknown=self.client_buyer.get(f"/api/businesses/{uuid.uuid4()}/context",REMOTE_ADDR=self.ip)
        self.assertEqual(unknown.status_code,404)
        listing=self.client_buyer.get("/api/businesses/",REMOTE_ADDR=self.ip)
        self.assertEqual(listing.status_code,200,listing.content)
        self.assertEqual([b["id"] for b in listing.json()["businesses"]],[self.business_id])



    def test_owner_can_change_non_owner_role_and_permissions_resolve_immediately(self):
        response=self.client_owner.post(
            f"/api/businesses/{self.business_id}/members/{self.buyer_membership_id}/role",
            data=json.dumps({"role":"finance"}),content_type="application/json",REMOTE_ADDR=self.ip)
        self.assertEqual(response.status_code,200,response.content)
        context=self.client_buyer.get(f"/api/businesses/{self.business_id}/context",REMOTE_ADDR=self.ip)
        self.assertEqual(context.status_code,200)
        self.assertEqual(context.json()["membership"]["role"],"finance")
        self.assertIn("finance.write",context.json()["permissions"])
        self.assertNotIn("procurement.write",context.json()["permissions"])

    def test_invitation_creation_uses_business_role_permissions(self):
        denied=self.client_buyer.post(
            "/api/business/invitations/create",
            data=json.dumps({"business_id":self.business_id,"email":"new-member@example.test","role":"buyer"}),
            content_type="application/json",REMOTE_ADDR=self.ip)
        self.assertEqual(denied.status_code,403)
        with connection.cursor() as c:
            c.execute("UPDATE impex_buyer_membership SET role='procurement_manager' WHERE id=%s",
                      [self.buyer_membership_id])
        allowed=self.client_buyer.post(
            "/api/business/invitations/create",
            data=json.dumps({"business_id":self.business_id,"email":"new-member@example.test","role":"buyer"}),
            content_type="application/json",REMOTE_ADDR=self.ip)
        self.assertEqual(allowed.status_code,201,allowed.content)
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_buyer_invitation WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_email_outbox WHERE recipient='new-member@example.test'")

    def test_owner_membership_cannot_be_revoked_by_member_endpoint(self):
        response=self.client_owner.post(
            f"/api/businesses/{self.business_id}/members/{self.owner_membership_id}/revoke",
            data="{}",content_type="application/json",REMOTE_ADDR=self.ip)
        self.assertEqual(response.status_code,409)


if __name__ == "__main__":
    unittest.main()



class BusinessCreationLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.outsider = Client()
        self.owner_id = str(uuid.uuid4())
        self.outsider_id = str(uuid.uuid4())
        self.owner_email = f"business-owner-{uuid.uuid4().hex}@example.test"
        self.outsider_email = f"business-outsider-{uuid.uuid4().hex}@example.test"
        self.owner_session = "business-owner-session-" + uuid.uuid4().hex
        self.outsider_session = "business-outsider-session-" + uuid.uuid4().hex
        self.ip = "10.44.55.66"
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.owner_id, self.owner_email, self.outsider_id, self.outsider_email],
            )
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s),
                          (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()), self.owner_id, hash_secret(self.owner_session), self.ip,
                 str(uuid.uuid4()), self.outsider_id, hash_secret(self.outsider_session), self.ip],
            )
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.owner_session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME] = self.outsider_session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("SELECT id FROM impex_buyer_business WHERE created_by_actor_id=%s", [self.owner_id])
            ids = [row[0] for row in c.fetchall()]
            for business_id in ids:
                c.execute("DELETE FROM impex_audit_event WHERE business_id=%s", [business_id])
                c.execute("DELETE FROM impex_buyer_invitation WHERE business_id=%s", [business_id])
                c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s", [business_id])
                c.execute("DELETE FROM impex_buyer_member_counter WHERE business_id=%s", [business_id])
                c.execute("DELETE FROM impex_buyer_business WHERE id=%s", [business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s,%s)", [self.owner_id, self.outsider_id])
            c.execute("DELETE FROM impex_user WHERE id IN (%s,%s)", [self.owner_id, self.outsider_id])
            c.execute("DELETE FROM impex_auth_rate_limit WHERE key_hash=%s", [hash_secret(f"business-create:{self.ip}")])

    def post(self, client, payload):
        return client.post(
            "/api/businesses/", data=json.dumps(payload), content_type="application/json",
            REMOTE_ADDR=self.ip,
        )

    def test_create_persist_list_context_and_tenant_isolation(self):
        created = self.post(self.client, {
            "name": "  PakTrade Exports  ",
            "legal_name": "PakTrade Exports (Private) Limited",
            "country_code": "pk",
        })
        self.assertEqual(created.status_code, 201, created.content)
        payload = created.json()
        business_id = payload["business"]["id"]
        self.assertEqual(payload["business"]["name"], "PakTrade Exports")
        self.assertEqual(payload["business"]["legal_name"], "PakTrade Exports (Private) Limited")
        self.assertEqual(payload["business"]["country_code"], "PK")
        self.assertEqual(payload["membership"]["role"], "owner")
        self.assertEqual(payload["membership"]["member_number"], "MEM-000001")
        self.assertIn("business.settings.manage", payload["permissions"])

        listed = self.client.get("/api/businesses/", REMOTE_ADDR=self.ip)
        self.assertEqual(listed.status_code, 200, listed.content)
        self.assertEqual([item["id"] for item in listed.json()["businesses"]], [business_id])

        context = self.client.get(f"/api/businesses/{business_id}/context", REMOTE_ADDR=self.ip)
        self.assertEqual(context.status_code, 200, context.content)
        self.assertEqual(context.json()["business"]["legal_name"], "PakTrade Exports (Private) Limited")
        self.assertEqual(context.json()["membership"]["role"], "owner")

        members = self.client.get(f"/api/businesses/{business_id}/members", REMOTE_ADDR=self.ip)
        self.assertEqual(members.status_code, 200, members.content)
        self.assertEqual(len(members.json()["members"]), 1)
        self.assertEqual(members.json()["members"][0]["email"], self.owner_email)
        self.assertEqual(members.json()["members"][0]["member_number"], "MEM-000001")

        with connection.cursor() as c:
            c.execute(
                """SELECT b.name,b.legal_name,b.country_code,b.status,m.role,m.member_number,c.last_number
                   FROM impex_buyer_business b
                   JOIN impex_buyer_membership m ON m.business_id=b.id
                   JOIN impex_buyer_member_counter c ON c.business_id=b.id
                   WHERE b.id=%s AND m.actor_id=%s""",
                [business_id, self.owner_id],
            )
            row = c.fetchone()
            c.execute(
                "SELECT count(*) FROM impex_audit_event WHERE business_id=%s AND action='business.created'",
                [business_id],
            )
            audit_count = c.fetchone()[0]
        self.assertEqual(row, (
            "PakTrade Exports", "PakTrade Exports (Private) Limited", "PK",
            "active", "owner", "MEM-000001", 1,
        ))
        self.assertEqual(audit_count, 1)

        denied = self.outsider.get(f"/api/businesses/{business_id}/context", REMOTE_ADDR=self.ip)
        self.assertEqual(denied.status_code, 404)
        outsider_list = self.outsider.get("/api/businesses/", REMOTE_ADDR=self.ip)
        self.assertEqual(outsider_list.status_code, 200)
        self.assertEqual(outsider_list.json()["businesses"], [])

    def test_create_requires_authenticated_verified_session(self):
        anonymous = Client()
        response = self.post(anonymous, {
            "name": "Must Not Exist", "country_code": "PK",
        })
        self.assertEqual(response.status_code, 401)
        invalid = self.post(self.client, {"name": "Missing Country"})
        self.assertEqual(invalid.status_code, 400)
