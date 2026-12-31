from __future__ import annotations

import json
import os
import unittest
import uuid

os.environ.setdefault("DJANGO_SETTINGS_MODULE","impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE","false")
import django
django.setup()

from django.conf import settings
from django.db import connection,DatabaseError,transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.core.management import call_command
from io import StringIO

from .security import hash_secret


class SupplierCandidateImportTests(unittest.TestCase):
    def setUp(self):
        self.user_id=str(uuid.uuid4())
        self.outsider_id=str(uuid.uuid4())
        self.buyer_id=str(uuid.uuid4())
        self.supplier_id=str(uuid.uuid4())
        self.session="supplier-candidate-"+uuid.uuid4().hex
        self.outsider_session="supplier-candidate-outsider-"+uuid.uuid4().hex
        self.client=Client()
        self.outsider=Client()
        with connection.cursor() as c:
            if connection.settings_dict.get("NAME", "").startswith("impex_test"):
                c.execute("DELETE FROM impex_supplier_profile WHERE public_name='Punjab Ceramics Works'")
                c.execute(
                    "DELETE FROM impex_business_trade_role WHERE business_id IN "
                    "(SELECT id FROM impex_buyer_business WHERE name='Verified Candidate Supplier')"
                )
            c.execute(
                """UPDATE impex_supplier_source_registry
                   SET data_use_status='not_reviewed',terms_evidence_url=NULL,
                       terms_reviewed_at=NULL,terms_reviewed_by=NULL
                   WHERE code='tdap_hems_exhibitors_2025'"""
            )
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.user_id,f"candidate-{uuid.uuid4().hex}@example.test",
                 self.outsider_id,f"candidate-outsider-{uuid.uuid4().hex}@example.test"])
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day','10.88.30.12'),
                          (%s,%s,%s,now()+interval '1 day','10.88.30.13')""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session),
                 str(uuid.uuid4()),self.outsider_id,hash_secret(self.outsider_session)])
            c.execute(
                """INSERT INTO impex_buyer_business (id,name,country_code,status,created_by_actor_id)
                   VALUES (%s,'Punjab Buyer Candidate Test','PK','active',%s)""",
                [self.buyer_id,self.user_id])
            c.execute(
                """INSERT INTO impex_buyer_membership (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.buyer_id,self.user_id])
        self.client.cookies[settings.SESSION_COOKIE_NAME]=self.session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME]=self.outsider_session

    def _csv(self):
        header="company_name,country_code,province,city,supplier_type,website,public_business_email,manufacturer_claimed,employee_count,year_established,certifications,product_categories,hs_codes,profile_summary,source_record_id,source_record_url,evidence_url\n"
        valid='Punjab Ceramics Works,PK,Punjab,Gujranwala,manufacturer,https://candidate.example.test,sales@candidate.example.test,true,40,2005,ISO 9001;CE,ceramics;sanitary ware,6910;6907,"Ceramic sanitary ware producer",HEMS-001,https://hems.tdap.gov.pk/exhibitors-directory/,https://hems.tdap.gov.pk/exhibitors-directory/\n'
        duplicate='Punjab Ceramics Works,PK,Punjab,Gujranwala,manufacturer,https://candidate.example.test,sales@candidate.example.test,true,40,2005,ISO 9001;CE,ceramics;sanitary ware,6910;6907,"Ceramic sanitary ware producer",HEMS-001,https://hems.tdap.gov.pk/exhibitors-directory/,https://hems.tdap.gov.pk/exhibitors-directory/\n'
        invalid='Wrong Source Ltd,PK,Punjab,Lahore,manufacturer,https://wrong.example.test,info@wrong.example.test,true,10,2010,,,,"Wrong source",HEMS-002,https://malicious.example.test/listing,https://malicious.example.test/listing\n'
        return (header+valid+duplicate+invalid).encode("utf-8")

    def tearDown(self):
        with connection.cursor() as c:
            c.execute(
                "UPDATE impex_supplier_candidate SET linked_supplier_business_id=NULL "
                "WHERE linked_supplier_business_id=%s",
                [self.supplier_id],
            )
            c.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s",[self.supplier_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s",[self.supplier_id])

    def test_private_import_review_and_verified_supplier_link(self):
        upload=SimpleUploadedFile("tdap-hems.csv",self._csv(),content_type="text/csv")
        response=self.client.post(
            f"/api/businesses/{self.buyer_id}/supplier-candidates/import",
            {"source_code":"tdap_hems_exhibitors_2025","file":upload})
        self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(response.json()["accepted"],1,response.content)
        self.assertEqual(response.json()["duplicates"],1)
        self.assertEqual(response.json()["rejected"],1)
        self.assertEqual(response.json()["initial_status"],"source_review_required")

        sources=self.client.get(f"/api/businesses/{self.buyer_id}/supplier-discovery/sources")
        self.assertEqual(sources.status_code,200,sources.content)
        self.assertIn("tdap_hems_exhibitors_2025",{x["code"] for x in sources.json()["sources"]})
        candidates=self.client.get(
            f"/api/businesses/{self.buyer_id}/supplier-candidates",
            {"manufacturer_only":"true","province":"Punjab","city":"Gujranwala"})
        self.assertEqual(candidates.status_code,200,candidates.content)
        self.assertEqual(candidates.json()["pagination"]["total"],1)
        candidate=candidates.json()["candidates"][0]
        self.assertEqual(candidate["status"],"source_review_required")
        self.assertEqual(candidate["public_business_email"],"sales@candidate.example.test")
        self.assertNotIn("contact_person",candidate)
        self.assertNotIn("phone",candidate)
        outsider=self.outsider.get(f"/api/businesses/{self.buyer_id}/supplier-candidates")
        self.assertEqual(outsider.status_code,404)

        blocked_response=self.client.post(
            f"/api/businesses/{self.buyer_id}/supplier-candidates/{candidate['id']}/review",
            data='{"status":"contact_approved"}',content_type="application/json")
        self.assertEqual(blocked_response.status_code,409)

        call_command("review_supplier_source",code="tdap_hems_exhibitors_2025",
                     data_use_status="contact_permitted",
                     terms_evidence_url="https://hems.tdap.gov.pk/terms",
                     notes="Operator reviewed source data-use terms.",
                     reviewed_by="test-operator",stdout=StringIO())
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,country_code,status,verification_status,created_by_actor_id)
                   VALUES (%s,'Verified Candidate Supplier','PK','active','approved',%s)""",
                [self.supplier_id,self.user_id])
            c.execute(
                """INSERT INTO impex_business_trade_role (id,business_id,role,status)
                   VALUES (%s,%s,'supplier','active')""",[str(uuid.uuid4()),self.supplier_id])
            c.execute(
                """INSERT INTO impex_supplier_profile
                   (business_id,public_name,description,supplier_type,website,city,region,country_code,
                    capabilities,certifications,publication_status)
                   VALUES (%s,'Punjab Ceramics Works','Verified public supplier','manufacturer',
                           'https://www.candidate.example.test','Gujranwala','Punjab','PK',
                           '["ceramics","sanitary ware"]'::jsonb,'["ISO 9001"]'::jsonb,'published')""",
                [self.supplier_id])
        approved=self.client.post(
            f"/api/businesses/{self.buyer_id}/supplier-candidates/{candidate['id']}/review",
            data='{"status":"contact_approved","notes":"Source permission checked; profile still requires normal supplier due diligence."}',
            content_type="application/json")
        self.assertEqual(approved.status_code,200,approved.content)
        linked=self.client.post(
            f"/api/businesses/{self.buyer_id}/supplier-candidates/{candidate['id']}/link",
            data=json.dumps({"supplier_business_id":self.supplier_id}),content_type="application/json")
        self.assertEqual(linked.status_code,200,linked.content)
        self.assertEqual(linked.json()["status"],"linked")
        with connection.cursor() as c:
            c.execute("SELECT source_data_status,linked_supplier_business_id FROM impex_supplier_candidate WHERE id=%s",[candidate["id"]])
            self.assertEqual(c.fetchone(),("linked",self.supplier_id))
            c.execute("SELECT count(*) FROM impex_supplier_candidate_event WHERE candidate_id=%s",[candidate["id"]])
            self.assertEqual(c.fetchone()[0],3)
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("DELETE FROM impex_supplier_candidate_event WHERE candidate_id=%s",[candidate["id"]])

    def test_csv_rejects_personal_contact_columns(self):
        payload=b"company_name,country_code,source_record_url,contact_person,phone\nExample Ltd,PK,https://hems.tdap.gov.pk/exhibitors-directory/,John Doe,03001234567\n"
        upload=SimpleUploadedFile("personal-data.csv",payload,content_type="text/csv")
        response=self.client.post(
            f"/api/businesses/{self.buyer_id}/supplier-candidates/import",
            {"source_code":"tdap_hems_exhibitors_2025","file":upload})
        self.assertEqual(response.status_code,400)


    def test_manual_business_submission_accepts_external_evidence_url(self):
        payload=(
            b"company_name,country_code,source_record_url,evidence_url" + bytes([10])
            + b"Independent Works,PK,https://example.org/company,https://example.org/company" + bytes([10])
        )
        upload=SimpleUploadedFile("manual-supplier.csv",payload,content_type="text/csv")
        response=self.client.post(
            f"/api/businesses/{self.buyer_id}/supplier-candidates/import",
            {"source_code":"manual_business_submission","file":upload})
        self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(response.json()["accepted"],1,response.content)
        self.assertEqual(response.json()["initial_status"],"internal_research")


class SupplierCandidateNormalizationTests(unittest.TestCase):
    def test_non_latin_company_names_are_preserved_and_distinct(self):
        from identity.supplier_candidates import _normalize_name
        self.assertEqual(_normalize_name("株式会社東京"), "株式会社東京")
        self.assertNotEqual(_normalize_name("株式会社東京"), _normalize_name("東京株式会社"))

    def test_ascii_company_name_normalization_remains_stable(self):
        from identity.supplier_candidates import _normalize_name
        self.assertEqual(_normalize_name("  Acme, Inc. "), "acme inc")
