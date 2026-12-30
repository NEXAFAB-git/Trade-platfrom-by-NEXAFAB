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


class ImporterEntityTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.outsider = Client()
        self.user_id = str(uuid.uuid4())
        self.outsider_id = str(uuid.uuid4())
        self.business_id = str(uuid.uuid4())
        self.session = "importer-session-" + uuid.uuid4().hex
        self.outsider_session = "importer-outsider-" + uuid.uuid4().hex
        self.ip = "10.91.82.73"
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.user_id, f"importer-{uuid.uuid4().hex}@example.test",
                 self.outsider_id, f"outsider-{uuid.uuid4().hex}@example.test"])
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s),
                          (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()), self.user_id, hash_secret(self.session), self.ip,
                 str(uuid.uuid4()), self.outsider_id, hash_secret(self.outsider_session), self.ip])
            c.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,country_code,status,created_by_actor_id)
                   VALUES (%s,'Importer Test Business','PK','active',%s)""",
                [self.business_id, self.user_id])
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()), self.business_id, self.user_id])
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME] = self.outsider_session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s", [self.business_id])
            c.execute("DELETE FROM impex_importer_sourcing_requirement WHERE importer_business_id=%s", [self.business_id])
            c.execute("DELETE FROM impex_importer_profile WHERE business_id=%s", [self.business_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s", [self.business_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s", [self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s", [self.business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s,%s)", [self.user_id,self.outsider_id])
            c.execute("DELETE FROM impex_user WHERE id IN (%s,%s)", [self.user_id,self.outsider_id])

    def request_json(self, client, method, path, payload=None):
        return getattr(client, method)(
            path, data=json.dumps(payload or {}), content_type="application/json", REMOTE_ADDR=self.ip)

    def test_profile_creation_activates_importer_role_and_is_idempotent(self):
        path=f"/api/businesses/{self.business_id}/importer-profile"
        payload={"importer_type":"wholesaler","importing_countries":["CN","TR"],
                 "destination_markets":["PK"],"preferred_origins":["CN"],
                 "product_categories":["Textiles"],"annual_import_volume_band":"USD 100k-500k",
                 "preferred_trade_terms":["FOB","CIF"],"profile_status":"active"}
        first=self.request_json(self.client,"put",path,payload)
        self.assertEqual(first.status_code,200,first.content)
        second=self.request_json(self.client,"put",path,payload)
        self.assertEqual(second.status_code,200,second.content)
        self.assertEqual(self.client.get(path).json()["profile"]["importer_type"],"wholesaler")
        self.assertEqual(self.client.get(path).json()["profile"]["profile_status"],"active")
        with connection.cursor() as c:
            c.execute("SELECT count(*) FROM impex_business_trade_role WHERE business_id=%s AND role='importer' AND status='active'",[self.business_id])
            self.assertEqual(c.fetchone()[0],1)
        suspended=self.request_json(self.client,"put",path,{"profile_status":"suspended"})
        self.assertEqual(suspended.status_code,200,suspended.content)
        self.assertEqual(suspended.json()["profile"]["profile_status"],"suspended")
        with connection.cursor() as c:
            c.execute("SELECT status FROM impex_business_trade_role WHERE business_id=%s AND role='importer'",[self.business_id])
            self.assertEqual(c.fetchone()[0],"suspended")

    def test_status_only_profile_update_preserves_existing_configuration(self):
        path=f"/api/businesses/{self.business_id}/importer-profile"
        original={
            "importer_type":"wholesaler",
            "importing_countries":["CN","TR"],
            "destination_markets":["PK","AE"],
            "preferred_origins":["CN"],
            "product_categories":["Textiles","Electronics"],
            "annual_import_volume_band":"USD 100k-500k",
            "preferred_trade_terms":["FOB","CIF"],
            "profile_status":"active",
        }
        created=self.request_json(self.client,"put",path,original)
        self.assertEqual(created.status_code,200,created.content)
        updated=self.request_json(self.client,"put",path,{"profile_status":"suspended"})
        self.assertEqual(updated.status_code,200,updated.content)
        profile=updated.json()["profile"]
        for field in (
            "importer_type","importing_countries","destination_markets",
            "preferred_origins","product_categories","annual_import_volume_band",
            "preferred_trade_terms",
        ):
            self.assertEqual(profile[field],original[field],field)
        self.assertEqual(profile["profile_status"],"suspended")
        cleared=self.request_json(self.client,"put",path,{"annual_import_volume_band":None})
        self.assertEqual(cleared.status_code,200,cleared.content)
        self.assertIsNone(cleared.json()["profile"]["annual_import_volume_band"])
        self.assertEqual(cleared.json()["profile"]["destination_markets"],["PK","AE"])

    def test_sourcing_requirement_create_list_patch_and_tenant_isolation(self):
        profile=f"/api/businesses/{self.business_id}/importer-profile"
        self.request_json(self.client,"put",profile,{"importer_type":"trading_company","profile_status":"active"})
        path=f"/api/businesses/{self.business_id}/sourcing-requirements"
        payload={"product_name":"500 GSM cotton towels","specifications":{"gsm":500,"material":"100% cotton"},
                 "quantity":"5000","unit":"piece","target_unit_price":"2.50","target_currency":"USD",
                 "origin_countries":["PK","TR"],"destination_country":"CH",
                 "required_certifications":["OEKO-TEX"],"status":"active","visibility":"private"}
        created=self.request_json(self.client,"post",path,payload)
        self.assertEqual(created.status_code,201,created.content)
        requirement_id=created.json()["requirement"]["id"]
        self.assertEqual(len(self.client.get(path).json()["requirements"]),1)
        detail=f"{path}/{requirement_id}"
        self.assertEqual(self.client.get(detail).status_code,200)
        updated=self.request_json(self.client,"patch",detail,{"status":"paused","visibility":"shared"})
        self.assertEqual(updated.status_code,200,updated.content)
        self.assertEqual(updated.json()["requirement"]["status"],"paused")
        listed=self.client.get(path+"?page=1&page_size=1")
        self.assertEqual(listed.status_code,200)
        self.assertEqual(listed.json()["pagination"]["total"],1)
        with connection.cursor() as c:
            c.execute(
                "SELECT count(*) FROM impex_audit_event WHERE business_id=%s AND action='importer.sourcing_requirement_updated' AND target_id=%s",
                [self.business_id, requirement_id],
            )
            self.assertEqual(c.fetchone()[0],1)
        self.assertEqual(self.outsider.get(detail).status_code,404)
        self.assertEqual(self.request_json(self.outsider,"post",path,payload).status_code,404)

    def test_requirement_activation_respects_importer_profile_lifecycle(self):
        profile=f"/api/businesses/{self.business_id}/importer-profile"
        path=f"/api/businesses/{self.business_id}/sourcing-requirements"
        self.request_json(self.client,"put",profile,{"importer_type":"trading_company"})
        payload={"product_name":"Cotton towels","quantity":"100","unit":"piece",
                 "destination_country":"CH","status":"active"}
        draft_profile=self.request_json(self.client,"post",path,payload)
        self.assertEqual(draft_profile.status_code,409)
        draft_requirement=self.request_json(
            self.client,"post",path,{"product_name":"Cotton towels","quantity":"10",
                                     "unit":"piece","destination_country":"CH"})
        self.assertEqual(draft_requirement.status_code,201,draft_requirement.content)
        requirement_id=draft_requirement.json()["requirement"]["id"]
        detail=f"{path}/{requirement_id}"
        blocked_activation=self.request_json(self.client,"patch",detail,{"status":"active"})
        self.assertEqual(blocked_activation.status_code,409)
        blocked_sharing=self.request_json(self.client,"patch",detail,{"visibility":"shared"})
        self.assertEqual(blocked_sharing.status_code,409)
        self.request_json(self.client,"put",profile,{"profile_status":"active"})
        activated=self.request_json(self.client,"patch",detail,{"status":"active"})
        self.assertEqual(activated.status_code,200,activated.content)
        self.request_json(self.client,"put",profile,{"profile_status":"suspended"})
        closed=self.request_json(self.client,"patch",detail,{"status":"closed"})
        self.assertEqual(closed.status_code,200,closed.content)
        suspended_profile=self.request_json(
            self.client,"post",path,{"product_name":"Cotton towels","quantity":"10",
                                     "unit":"piece","destination_country":"CH"})
        self.assertEqual(suspended_profile.status_code,409)

    def test_requirement_delivery_date_requires_strict_iso_format(self):
        profile=f"/api/businesses/{self.business_id}/importer-profile"
        self.request_json(self.client,"put",profile,{"importer_type":"trading_company"})
        path=f"/api/businesses/{self.business_id}/sourcing-requirements"
        payload={"product_name":"Cotton towels","quantity":"10","unit":"piece",
                 "destination_country":"CH","target_delivery_date":"20270101"}
        invalid=self.request_json(self.client,"post",path,payload)
        self.assertEqual(invalid.status_code,400)
        payload["target_delivery_date"]="2027-01-01"
        payload["origin_countries"]=["Pakistan"]
        invalid_origin=self.request_json(self.client,"post",path,payload)
        self.assertEqual(invalid_origin.status_code,400)
        payload["origin_countries"]=["PK"]
        valid=self.request_json(self.client,"post",path,payload)
        self.assertEqual(valid.status_code,201,valid.content)

    def test_buyer_can_edit_importer_configuration_but_cannot_change_lifecycle(self):
        profile=f"/api/businesses/{self.business_id}/importer-profile"
        created=self.request_json(
            self.client,"put",profile,
            {"importer_type":"wholesaler","product_categories":["Textiles"]},
        )
        self.assertEqual(created.status_code,200,created.content)
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'buyer','active','MEM-000002')""",
                [str(uuid.uuid4()),self.business_id,self.outsider_id],
            )
        ordinary_update=self.request_json(
            self.outsider,"put",profile,{"product_categories":["Electronics"]},
        )
        self.assertEqual(ordinary_update.status_code,200,ordinary_update.content)
        self.assertEqual(
            ordinary_update.json()["profile"]["product_categories"],["Electronics"],
        )
        forbidden_activation=self.request_json(
            self.outsider,"put",profile,{"profile_status":"active"},
        )
        self.assertEqual(forbidden_activation.status_code,403,forbidden_activation.content)
        forbidden_suspension=self.request_json(
            self.outsider,"put",profile,{"profile_status":"suspended"},
        )
        self.assertEqual(forbidden_suspension.status_code,403,forbidden_suspension.content)
        owner_activation=self.request_json(
            self.client,"put",profile,{"profile_status":"active"},
        )
        self.assertEqual(owner_activation.status_code,200,owner_activation.content)
        self.assertEqual(owner_activation.json()["profile"]["profile_status"],"active")

    def test_profile_requires_membership_and_rejects_invalid_values(self):
        path=f"/api/businesses/{self.business_id}/importer-profile"
        invalid=self.request_json(self.client,"put",path,{"importer_type":"unknown"})
        self.assertEqual(invalid.status_code,400)
        malformed=self.request_json(self.client,"put",path,{"importer_type":[]})
        self.assertEqual(malformed.status_code,400)
        invalid_country=self.request_json(self.client,"put",path,{"importing_countries":["Pakistan"]})
        self.assertEqual(invalid_country.status_code,400)
        invalid_status=self.request_json(self.client,"put",path,{"profile_status":"published"})
        self.assertEqual(invalid_status.status_code,400)
        malformed_status=self.request_json(self.client,"put",path,{"profile_status":[]})
        self.assertEqual(malformed_status.status_code,400)
        outsider=self.request_json(self.outsider,"put",path,{"importer_type":"wholesaler"})
        self.assertEqual(outsider.status_code,404)

    def test_requirement_requires_profile_and_valid_quantity(self):
        path=f"/api/businesses/{self.business_id}/sourcing-requirements"
        missing=self.request_json(self.client,"post",path,{"product_name":"Cotton towels","quantity":"1","unit":"piece","destination_country":"CH"})
        self.assertEqual(missing.status_code,409)
        self.request_json(self.client,"put",f"/api/businesses/{self.business_id}/importer-profile",{})
        invalid=self.request_json(self.client,"post",path,{"product_name":"Cotton towels","quantity":"0","unit":"piece","destination_country":"CH"})
        self.assertEqual(invalid.status_code,400)
        blank_product=self.request_json(
            self.client,"post",path,{"product_name":"Cotton towels","quantity":"1","unit":"piece",
                                     "destination_country":"CH","product_id":""})
        self.assertEqual(blank_product.status_code,400)
        blank_hs_code=self.request_json(
            self.client,"post",path,{"product_name":"Cotton towels","quantity":"1","unit":"piece",
                                     "destination_country":"CH","hs_code_id":""})
        self.assertEqual(blank_hs_code.status_code,400)


if __name__ == "__main__":
    unittest.main()
