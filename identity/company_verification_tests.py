from __future__ import annotations

import json
import os
import tempfile
import uuid
import unittest

os_import = __import__("os")
os_import.environ.setdefault("DJANGO_SETTINGS_MODULE", "impex.settings")
os_import.environ.setdefault("IMPEX_COOKIE_SECURE", "false")
import django
django.setup()

from django.conf import settings
from django.db import connection
from django.test import Client
from django.core.files.uploadedfile import SimpleUploadedFile

from .security import hash_secret


class CompanyVerificationTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.user_id = str(uuid.uuid4())
        self.business_id = str(uuid.uuid4())
        self.email = f"company-{uuid.uuid4().hex}@example.test"
        self.session = "company-session-" + uuid.uuid4().hex
        self.ip = "10.80.90.10"
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now())""", [self.user_id,self.email],
            )
            cursor.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session),self.ip],
            )
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.session

    def tearDown(self):
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM impex_business_document WHERE business_id=%s",[self.business_id])
            cursor.execute("DELETE FROM impex_audit_event WHERE actor_user_id=%s",[self.user_id])
            cursor.execute("DELETE FROM impex_platform_reviewer WHERE user_id=%s",[self.user_id])
            cursor.execute("DELETE FROM impex_auth_rate_limit WHERE key_hash=%s",[hash_secret(f"business-create:{self.ip}")])
            cursor.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            cursor.execute("DELETE FROM impex_buyer_member_counter WHERE business_id=%s",[self.business_id])
            cursor.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            cursor.execute("DELETE FROM impex_auth_session WHERE user_id=%s",[self.user_id])
            cursor.execute("DELETE FROM impex_user WHERE id=%s",[self.user_id])

    def post_json(self, path, data):
        return self.client.post(path, data=json.dumps(data), content_type="application/json", REMOTE_ADDR=self.ip)

    def create_company(self):
        response = self.post_json("/api/businesses/", {
            "name":"Verification Test Company","legal_name":"Verification Test Company Ltd",
            "country_code":"PK","registration_number":"TEST-REG-001",
            "business_type":"manufacturer","city":"Gujranwala",
        })
        self.assertEqual(response.status_code,201,response.content)
        self.business_id = response.json()["business"]["id"]
        return response.json()

    def test_company_creation_creates_pending_business_and_owner_membership(self):
        result = self.create_company()
        self.assertEqual(result["business"]["status"],"active")
        status = self.client.get(f"/api/businesses/{self.business_id}/verification",REMOTE_ADDR=self.ip)
        self.assertEqual(status.status_code,200,status.content)
        self.assertEqual(status.json()["business"]["verification_status"],"not_submitted")
        self.assertEqual(result["membership"]["role"],"owner")
        self.assertEqual(result["membership"]["member_number"],"MEM-000001")
        with connection.cursor() as cursor:
            cursor.execute("SELECT status,verification_status FROM impex_buyer_business WHERE id=%s",[self.business_id])
            self.assertEqual(cursor.fetchone(),("active","not_submitted"))


    def test_registration_document_upload_download_and_submission(self):
        self.create_company()
        document_bytes = b"%PDF-1.4\\nIMPEX verification test document\\n"
        previous_root = os.environ.get("IMPEX_PRIVATE_DOCUMENT_ROOT")
        with tempfile.TemporaryDirectory() as storage_root:
            os.environ["IMPEX_PRIVATE_DOCUMENT_ROOT"] = storage_root
            try:
                upload = self.client.post(
                    f"/api/businesses/{self.business_id}/verification/documents",
                    data={
                        "document_type": "registration_certificate",
                        "file": SimpleUploadedFile("registration.pdf", document_bytes, content_type="application/pdf"),
                    },
                    REMOTE_ADDR=self.ip,
                )
                self.assertEqual(upload.status_code, 201, upload.content)
                document_id = upload.json()["document"]["id"]
                downloaded = self.client.get(
                    f"/api/businesses/{self.business_id}/verification/documents/{document_id}",
                    REMOTE_ADDR=self.ip,
                )
                self.assertEqual(downloaded.status_code, 200)
                self.assertEqual(b"".join(downloaded.streaming_content), document_bytes)
                submitted = self.post_json(
                    f"/api/businesses/{self.business_id}/verification/submit", {}
                )
                self.assertEqual(submitted.status_code, 200, submitted.content)
                status = self.client.get(
                    f"/api/businesses/{self.business_id}/verification", REMOTE_ADDR=self.ip
                )
                self.assertEqual(status.json()["business"]["verification_status"], "submitted")
            finally:
                if previous_root is None:
                    os.environ.pop("IMPEX_PRIVATE_DOCUMENT_ROOT", None)
                else:
                    os.environ["IMPEX_PRIVATE_DOCUMENT_ROOT"] = previous_root

    def test_submission_requires_registration_certificate(self):
        self.create_company()
        response = self.post_json(f"/api/businesses/{self.business_id}/verification/submit",{})
        self.assertEqual(response.status_code,400)
        self.assertIn("registration certificate",response.json()["detail"].lower())

    def test_company_owner_cannot_access_platform_reviewer_queue(self):
        self.create_company()
        response = self.client.get("/api/businesses/platform/verification/queue",REMOTE_ADDR=self.ip)
        self.assertEqual(response.status_code,403)


    def test_reviewer_cannot_decide_a_business_they_belong_to(self):
        self.create_company()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO impex_platform_reviewer (user_id,role) VALUES (%s,'reviewer')",
                [self.user_id],
            )
            cursor.execute(
                "UPDATE impex_buyer_business SET verification_status='submitted' WHERE id=%s",
                [self.business_id],
            )
        response = self.post_json(
            f"/api/businesses/platform/verification/{self.business_id}/decision",
            {"decision":"approved"},
        )
        self.assertEqual(response.status_code,403,response.content)
        with connection.cursor() as cursor:
            cursor.execute("SELECT verification_status,status FROM impex_buyer_business WHERE id=%s",[self.business_id])
            self.assertEqual(cursor.fetchone(),("submitted","active"))

    def test_reviewer_grant_is_separate_from_business_membership(self):
        self.create_company()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO impex_platform_reviewer (user_id,role) VALUES (%s,'reviewer')",
                [self.user_id],
            )
        response = self.client.get("/api/businesses/platform/verification/queue",REMOTE_ADDR=self.ip)
        self.assertEqual(response.status_code,200,response.content)


if __name__ == "__main__":
    unittest.main()
