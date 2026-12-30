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
from .security import hash_secret


class SupplierDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.outsider = Client()
        self.importer_user = str(uuid.uuid4())
        self.supplier_user = str(uuid.uuid4())
        self.outsider_user = str(uuid.uuid4())
        self.importer_id = str(uuid.uuid4())
        self.supplier_id = str(uuid.uuid4())
        self.importer_session = "discovery-importer-" + uuid.uuid4().hex
        self.supplier_session = "discovery-supplier-" + uuid.uuid4().hex
        self.outsider_session = "discovery-outsider-" + uuid.uuid4().hex
        self.product_id = str(uuid.uuid4())
        self.hs_code_id = str(uuid.uuid4())
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.importer_user,f"discovery-i-{uuid.uuid4().hex}@example.test",
                 self.supplier_user,f"discovery-s-{uuid.uuid4().hex}@example.test",
                 self.outsider_user,f"discovery-o-{uuid.uuid4().hex}@example.test"],
            )
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at)
                   VALUES (%s,%s,%s,now()+interval '1 day'),(%s,%s,%s,now()+interval '1 day'),(%s,%s,%s,now()+interval '1 day')""",
                [str(uuid.uuid4()),self.importer_user,hash_secret(self.importer_session),
                 str(uuid.uuid4()),self.supplier_user,hash_secret(self.supplier_session),
                 str(uuid.uuid4()),self.outsider_user,hash_secret(self.outsider_session)],
            )
            c.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,country_code,status,verification_status,created_by_actor_id)
                   VALUES (%s,'Importer Discovery Co','PK','active','approved',%s),
                          (%s,'Manufacturer Discovery Co','TR','active','approved',%s)""",
                [self.importer_id,self.importer_user,self.supplier_id,self.supplier_user],
            )
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001'),
                          (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.importer_id,self.importer_user,
                 str(uuid.uuid4()),self.supplier_id,self.supplier_user],
            )
            c.execute(
                """INSERT INTO impex_importer_profile (business_id,profile_status)
                   VALUES (%s,'active')""", [self.importer_id],
            )
            c.execute(
                """INSERT INTO impex_supplier_profile
                   (business_id,country_code,public_name,supplier_type,capabilities,certifications,publication_status)
                   VALUES (%s,'TR','Anatolia Cotton Mills','manufacturer',
                           '["cotton towels","woven home textiles"]'::jsonb,
                           '["OEKO-TEX","ISO 9001"]'::jsonb,'published')""",
                [self.supplier_id],
            )
            c.execute(
                """INSERT INTO impex_hs_code
                   (id,nomenclature,nomenclature_version,code,description,jurisdiction_country)
                   VALUES (%s,'HS','2022','630260','Toilet linen and kitchen linen','TR')""",
                [self.hs_code_id],
            )
            c.execute(
                """INSERT INTO impex_product
                   (id,name,description,hs_code_id,created_by_business_id)
                   VALUES (%s,'Cotton Kitchen Towels','Woven cotton towels',%s,%s)""",
                [self.product_id,self.hs_code_id,self.supplier_id],
            )
            c.execute(
                """INSERT INTO impex_supplier_listing
                   (id,supplier_business_id,product_id,sku,status,publication_status,origin_country)
                   VALUES (%s,%s,%s,'TOWEL-001','active','published','TR')""",
                [str(uuid.uuid4()),self.supplier_id,self.product_id],
            )
            c.execute(
                """INSERT INTO impex_business_trade_role (id,business_id,role,status)
                   VALUES (%s,%s,'supplier','active') ON CONFLICT (business_id,role) DO NOTHING""",
                [str(uuid.uuid4()),self.supplier_id],
            )
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.importer_session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME] = self.outsider_session
        self.requirement_id = str(uuid.uuid4())
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_importer_sourcing_requirement
                   (id,importer_business_id,product_id,hs_code_id,product_name,quantity,unit,
                    origin_countries,destination_country,required_certifications,status,visibility,created_by_user_id)
                   VALUES (%s,%s,%s,%s,'Cotton Kitchen Towels',1000,'piece',
                           '["TR"]'::jsonb,'PK','["OEKO-TEX"]'::jsonb,'active','private',%s)""",
                [self.requirement_id,self.importer_id,self.product_id,self.hs_code_id,self.importer_user],
            )

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s", [self.importer_id])
            c.execute("DELETE FROM impex_supplier_qualification WHERE importer_business_id=%s", [self.importer_id])
            c.execute("DELETE FROM impex_importer_sourcing_requirement WHERE importer_business_id=%s", [self.importer_id])
            c.execute("DELETE FROM impex_importer_profile WHERE business_id=%s", [self.importer_id])
            c.execute("DELETE FROM impex_supplier_listing WHERE supplier_business_id=%s", [self.supplier_id])
            c.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s", [self.supplier_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s", [self.supplier_id])
            c.execute("DELETE FROM impex_product WHERE id=%s", [self.product_id])
            c.execute("DELETE FROM impex_hs_code WHERE id=%s", [self.hs_code_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id IN (%s,%s)", [self.importer_id,self.supplier_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id IN (%s,%s)", [self.importer_id,self.supplier_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s,%s,%s)", [self.importer_user,self.supplier_user,self.outsider_user])
            c.execute("DELETE FROM impex_user WHERE id IN (%s,%s,%s)", [self.importer_user,self.supplier_user,self.outsider_user])

    def test_requirement_match_and_buyer_private_qualification_lifecycle(self):
        path = f"/api/businesses/{self.importer_id}/sourcing-requirements/{self.requirement_id}/matches"
        matches = self.client.get(path)
        self.assertEqual(matches.status_code, 200, matches.content)
        self.assertEqual(matches.json()["pagination"]["total"], 1)
        match = matches.json()["matches"][0]
        self.assertEqual(match["business_id"], self.supplier_id)
        self.assertGreaterEqual(match["match_score"], 90)
        self.assertIn("Exact catalog product match", match["match_reasons"])
        self.assertEqual(match["certification_evidence_status"], "supplier-declared; not independently verified")

        created = self.client.post(
            f"/api/businesses/{self.importer_id}/supplier-qualifications",
            data=json.dumps({"supplier_business_id":self.supplier_id,"sourcing_requirement_id":self.requirement_id}),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        qualification_id = created.json()["qualification"]["id"]
        updated = self.client.patch(
            f"/api/businesses/{self.importer_id}/supplier-qualifications/{qualification_id}",
            data=json.dumps({"status":"qualified","notes":"Samples and capacity reviewed by buyer."}),
            content_type="application/json",
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["qualification"]["status"], "qualified")
        self.assertEqual(len(self.client.get(
            f"/api/businesses/{self.importer_id}/supplier-qualifications?requirement_id={self.requirement_id}"
        ).json()["qualifications"]), 1)

    def test_private_requirement_matches_are_not_visible_to_non_members(self):
        path = f"/api/businesses/{self.importer_id}/sourcing-requirements/{self.requirement_id}/matches"
        self.assertEqual(self.outsider.get(path).status_code, 404)
        self.assertEqual(self.outsider.get(
            f"/api/businesses/{self.importer_id}/supplier-qualifications"
        ).status_code, 404)

    def test_unpublished_or_unverified_supplier_is_not_discoverable(self):
        with connection.cursor() as c:
            c.execute("UPDATE impex_supplier_profile SET publication_status='draft' WHERE business_id=%s", [self.supplier_id])
        path = f"/api/businesses/{self.importer_id}/sourcing-requirements/{self.requirement_id}/matches"
        self.assertEqual(self.client.get(path).json()["pagination"]["total"], 0)

    def test_qualification_cannot_be_created_for_unmatched_supplier(self):
        response = self.client.post(
            f"/api/businesses/{self.importer_id}/supplier-qualifications",
            data=json.dumps({"supplier_business_id":str(uuid.uuid4()),"sourcing_requirement_id":self.requirement_id}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
