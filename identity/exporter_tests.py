from __future__ import annotations

import json
import os
import unittest
import uuid
import tempfile

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE", "false")
import django
django.setup()

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from .security import hash_secret


class ExporterConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.client=Client()
        self.outsider=Client()
        self.user_id=str(uuid.uuid4())
        self.outsider_id=str(uuid.uuid4())
        self.business_id=str(uuid.uuid4())
        self.private_root=tempfile.TemporaryDirectory(prefix="impex-exporter-evidence-")
        os.environ["IMPEX_PRIVATE_DOCUMENT_ROOT"]=self.private_root.name
        self.session="exporter-session-"+uuid.uuid4().hex
        self.outsider_session="exporter-outsider-"+uuid.uuid4().hex
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.user_id,f"exporter-{uuid.uuid4().hex}@example.test",
                 self.outsider_id,f"exporter-outsider-{uuid.uuid4().hex}@example.test"],
            )
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at)
                   VALUES (%s,%s,%s,now()+interval '1 day'),(%s,%s,%s,now()+interval '1 day')""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session),
                 str(uuid.uuid4()),self.outsider_id,hash_secret(self.outsider_session)],
            )
            c.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,country_code,status,verification_status,created_by_actor_id)
                   VALUES (%s,'Exporter Test Co','PK','active','approved',%s)""",
                [self.business_id,self.user_id],
            )
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.business_id,self.user_id],
            )
        self.client.cookies[settings.SESSION_COOKIE_NAME]=self.session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME]=self.outsider_session
        self.request(self.client,"put",f"/api/businesses/{self.business_id}/supplier-profile",
                     {"supplier_type":"exporter","publication_status":"published",
                      "public_name":"Punjab Textile Exporters"})

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_exporter_credential WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_offer_price WHERE supplier_listing_id IN (SELECT id FROM impex_supplier_listing WHERE supplier_business_id=%s)",[self.business_id])
            c.execute("DELETE FROM impex_supplier_listing WHERE supplier_business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_business_contact_assignment WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_business_contact WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_importer_sourcing_requirement WHERE importer_business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_importer_profile WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s",[self.business_id])
            # Catalog products created by this test business have a RESTRICT FK
            # to impex_buyer_business; remove them before deleting the business.
            c.execute("DELETE FROM impex_product WHERE created_by_business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s,%s)",[self.user_id,self.outsider_id])
            c.execute("DELETE FROM impex_user WHERE id IN (%s,%s)",[self.user_id,self.outsider_id])
        os.environ.pop("IMPEX_PRIVATE_DOCUMENT_ROOT",None)
        self.private_root.cleanup()

    def request(self,client,method,path,payload=None):
        return getattr(client,method)(path,data=json.dumps(payload or {}),content_type="application/json")

    def test_exporter_configuration_capacity_terms_and_public_markets(self):
        product=self.request(self.client,"post","/api/catalog/products",{
            "business_id":self.business_id,"name":"Cotton Bath Towel","hs_code_id":None,
            "attributes":{"gsm":500}})
        self.assertEqual(product.status_code,201,product.content)
        product_id=product.json()["product_id"]
        config=self.request(self.client,"put",f"/api/businesses/{self.business_id}/exporter-profile",{
            "export_markets":["CH","DE","ch"],
            "annual_export_volume_band":"10,000–50,000 pieces",
            "export_capacity":[{"product_id":product_id,"annual_quantity":"125000.500000","unit":"piece"}],
            "preferred_trade_terms":["FOB","CIF"]})
        self.assertEqual(config.status_code,200,config.content)
        self.assertEqual(config.json()["readiness_status"],"ready")
        profile=self.client.get(f"/api/businesses/{self.business_id}/exporter-profile")
        self.assertEqual(profile.status_code,200,profile.content)
        exporter=profile.json()["exporter"]
        self.assertEqual(exporter["export_markets"],["CH","DE"])
        self.assertEqual(exporter["export_capacity"][0]["annual_quantity"],"125000.500000")
        self.assertEqual(exporter["preferred_trade_terms"],["FOB","CIF"])
        public_exporters=self.client.get("/api/catalog/exporters?market=CH")
        self.assertEqual(public_exporters.status_code,200,public_exporters.content)
        self.assertEqual(public_exporters.json()["exporters"][0]["export_markets"],["CH","DE"])
        self.assertEqual(self.client.get("/api/catalog/exporters?market=US").json()["pagination"]["total"],0)
        public=self.client.get("/api/catalog/suppliers?country=PK&type=exporter")
        self.assertEqual(public.status_code,200,public.content)

    def test_exporter_credential_evidence_is_private_and_downloadable_to_authorized_members(self):
        base=f"/api/businesses/{self.business_id}/exporter-credentials"
        created=self.request(self.client,"post",base,{"credential_type":"export_license","name":"Export Permit","issuing_country":"PK"})
        self.assertEqual(created.status_code,201,created.content)
        credential_id=created.json()["credential_id"]
        evidence_path=f"{base}/{credential_id}/evidence"
        upload=self.client.post(evidence_path,{"file":SimpleUploadedFile("permit.pdf",b"%PDF-1.4 private permit",content_type="application/pdf")})
        self.assertEqual(upload.status_code,201,upload.content)
        downloaded=self.client.get(evidence_path)
        self.assertEqual(downloaded.status_code,200)
        self.assertEqual(b"".join(downloaded.streaming_content),b"%PDF-1.4 private permit")
        self.assertEqual(self.outsider.get(evidence_path).status_code,404)
    def test_pdf_jpeg_png_evidence_signatures_and_invalid_payloads(self):
        base=f"/api/businesses/{self.business_id}/exporter-credentials"
        evidence_types=[
            ("jpeg","image/jpeg",b"\xff\xd8\xff\xe0\x00\x10JFIF"),
            ("png","image/png",b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),
        ]
        for label,expected_type,payload in evidence_types:
            with self.subTest(file_type=label):
                created=self.request(self.client,"post",base,{
                    "credential_type":"certificate","name":f"{label.upper()} certificate",
                    "issuing_country":"PK"})
                self.assertEqual(created.status_code,201,created.content)
                evidence_path=f"{base}/{created.json()['credential_id']}/evidence"
                uploaded=self.client.post(evidence_path,{
                    "file":SimpleUploadedFile(f"proof.{label}",payload,
                                               content_type="application/octet-stream")})
                self.assertEqual(uploaded.status_code,201,uploaded.content)
                downloaded=self.client.get(evidence_path)
                self.assertEqual(downloaded.status_code,200)
                self.assertEqual(downloaded["Content-Type"],expected_type)
                self.assertEqual(b"".join(downloaded.streaming_content),payload)

        created=self.request(self.client,"post",base,{
            "credential_type":"certificate","name":"Invalid image",
            "issuing_country":"PK"})
        self.assertEqual(created.status_code,201,created.content)
        invalid_path=f"{base}/{created.json()['credential_id']}/evidence"
        invalid=self.client.post(invalid_path,{
            "file":SimpleUploadedFile("fake.png",b"not-a-real-signature",
                                      content_type="image/png")})
        self.assertEqual(invalid.status_code,400,invalid.content)

    def test_credential_mutations_roll_back_when_audit_insert_fails(self):
        base=f"/api/businesses/{self.business_id}/exporter-credentials"
        # A credential created before the injected audit failure is the target
        # for the deactivation rollback assertion.
        existing=self.request(self.client,"post",base,{
            "credential_type":"export_license","name":"Existing permit",
            "issuing_country":"PK"})
        self.assertEqual(existing.status_code,201,existing.content)
        existing_id=existing.json()["credential_id"]

        with connection.cursor() as c:
            c.execute("""
                CREATE OR REPLACE FUNCTION impex_test_fail_credential_audit()
                RETURNS trigger AS $function$
                BEGIN
                    IF NEW.action IN (
                        'business.exporter_credential_declared',
                        'business.exporter_credential_deactivated'
                    ) THEN
                        RAISE EXCEPTION 'injected credential audit failure';
                    END IF;
                    RETURN NEW;
                END;
                $function$ LANGUAGE plpgsql
            """)
            c.execute("""
                CREATE TRIGGER impex_test_fail_credential_audit_trigger
                BEFORE INSERT ON impex_audit_event
                FOR EACH ROW EXECUTE FUNCTION impex_test_fail_credential_audit()
            """)
        try:
            with self.assertRaises(Exception):
                self.request(self.client,"post",base,{
                    "credential_type":"certificate","name":"Must roll back",
                    "issuing_country":"PK"})
            with connection.cursor() as c:
                c.execute(
                    "SELECT count(*) FROM impex_exporter_credential WHERE business_id=%s AND name='Must roll back' AND deleted_at IS NULL",
                    [self.business_id],
                )
                self.assertEqual(c.fetchone()[0],0)

            with self.assertRaises(Exception):
                self.request(self.client,"delete",f"{base}/{existing_id}")
            with connection.cursor() as c:
                c.execute(
                    "SELECT deleted_at FROM impex_exporter_credential WHERE id=%s AND business_id=%s",
                    [existing_id,self.business_id],
                )
                self.assertIsNone(c.fetchone()[0])
        finally:
            with connection.cursor() as c:
                c.execute("DROP TRIGGER IF EXISTS impex_test_fail_credential_audit_trigger ON impex_audit_event")
                c.execute("DROP FUNCTION IF EXISTS impex_test_fail_credential_audit()")

    def test_invalid_exporter_data_and_tenant_access_are_rejected(self):
        path=f"/api/businesses/{self.business_id}/exporter-profile"
        self.assertEqual(self.client.get("/api/catalog/exporters").json()["pagination"]["total"],0)
        self.assertEqual(self.client.get("/api/catalog/suppliers?type=exporter").json()["pagination"]["total"],0)
        bad_terms=self.request(self.client,"put",path,{"preferred_trade_terms":["FOOB"]})
        self.assertEqual(bad_terms.status_code,400)
        bad_market=self.request(self.client,"put",path,{"export_markets":["Switzerland"]})
        self.assertEqual(bad_market.status_code,400)
        self.assertEqual(self.outsider.get(path).status_code,404)
        self.assertEqual(self.request(self.outsider,"put",path,{"export_markets":["CH"]}).status_code,404)

    def test_credentials_are_declared_not_self_verified_and_can_be_deactivated(self):
        path=f"/api/businesses/{self.business_id}/exporter-credentials"
        created=self.request(self.client,"post",path,{
            "credential_type":"export_license","name":"Export Registration",
            "credential_number":"EXP-12345","issuing_country":"PK",
            "valid_from":"2026-01-01","valid_until":"2028-01-01",
            "evidence_url":"https://example.test/evidence/EXP-12345"})
        self.assertEqual(created.status_code,201,created.content)
        credential_id=created.json()["credential_id"]
        self.assertEqual(created.json()["verification_status"],"declared")
        self.assertEqual(self.outsider.get(f"/api/businesses/{self.business_id}/exporter-profile").status_code,404)
        self.assertEqual(self.request(self.client,"delete",f"{path}/{credential_id}").status_code,200)
        self.assertEqual(self.client.get(f"/api/businesses/{self.business_id}/exporter-profile").json()["exporter"]["credentials"],[])
        invalid=self.request(self.client,"post",path,{
            "credential_type":"export_license","name":"Bad Evidence",
            "issuing_country":"PK","evidence_url":"http://example.test/file"})
        self.assertEqual(invalid.status_code,400)


if __name__=="__main__":
    unittest.main()
