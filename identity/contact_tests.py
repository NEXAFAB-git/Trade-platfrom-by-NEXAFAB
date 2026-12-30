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


class BusinessContactTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.outsider = Client()
        self.viewer = Client()
        self.user_id = str(uuid.uuid4())
        self.outsider_id = str(uuid.uuid4())
        self.viewer_id = str(uuid.uuid4())
        self.business_id = str(uuid.uuid4())
        self.session = "contact-session-" + uuid.uuid4().hex
        self.outsider_session = "contact-outsider-" + uuid.uuid4().hex
        self.viewer_session = "contact-viewer-" + uuid.uuid4().hex
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.user_id,f"contact-{uuid.uuid4().hex}@example.test",
                 self.outsider_id,f"contact-outsider-{uuid.uuid4().hex}@example.test",
                 self.viewer_id,f"contact-viewer-{uuid.uuid4().hex}@example.test"],
            )
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at)
                   VALUES (%s,%s,%s,now()+interval '1 day'),(%s,%s,%s,now()+interval '1 day'),
                          (%s,%s,%s,now()+interval '1 day')""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session),
                 str(uuid.uuid4()),self.outsider_id,hash_secret(self.outsider_session),
                 str(uuid.uuid4()),self.viewer_id,hash_secret(self.viewer_session)],
            )
            c.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,country_code,status,verification_status,created_by_actor_id)
                   VALUES (%s,'Contact Test Business','PK','active','approved',%s)""",
                [self.business_id,self.user_id],
            )
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.business_id,self.user_id],
            )
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'viewer','active','MEM-000002')""",
                [str(uuid.uuid4()),self.business_id,self.viewer_id],
            )
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME] = self.outsider_session
        self.viewer.cookies[settings.SESSION_COOKIE_NAME] = self.viewer_session
        self.request_json(self.client,"put",f"/api/businesses/{self.business_id}/importer-profile",
                          {"profile_status":"active"})
        self.request_json(self.client,"put",f"/api/businesses/{self.business_id}/supplier-profile",
                          {"supplier_type":"exporter","publication_status":"published",
                           "contact_email":"legacy@example.test","contact_phone":"+923009999999"})

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_business_contact_assignment WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_business_contact WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_importer_sourcing_requirement WHERE importer_business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_importer_profile WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id IN (%s,%s,%s)",[self.user_id,self.outsider_id,self.viewer_id])
            c.execute("DELETE FROM impex_user WHERE id IN (%s,%s,%s)",[self.user_id,self.outsider_id,self.viewer_id])

    def request_json(self, client, method, path, payload=None):
        return getattr(client,method)(
            path,data=json.dumps(payload or {}),content_type="application/json")

    def test_shared_contact_can_be_assigned_to_both_roles_and_public_contacts_are_independent(self):
        base=f"/api/businesses/{self.business_id}/contacts"
        created=self.request_json(self.client,"post",base,{
            "full_name":"Ayesha Khan","job_title":"Trade Manager","department":"International Trade",
            "email":"ayesha@example.test","phone":"+923001234567"})
        self.assertEqual(created.status_code,201,created.content)
        contact_id=created.json()["contact"]["id"]
        second=self.request_json(self.client,"post",base,{
            "full_name":"Bilal Ahmed","email":"bilal@example.test"})
        self.assertEqual(second.status_code,201,second.content)
        second_id=second.json()["contact"]["id"]
        shared=self.request_json(self.client,"post",base,{
            "full_name":"Omar Shared","email":"omar@example.test"})
        self.assertEqual(shared.status_code,201,shared.content)
        shared_id=shared.json()["contact"]["id"]
        self.assertEqual(self.request_json(self.client,"put",f"{base}/{shared_id}/roles/importer",{
            "responsibility":"Shared trade operations","visibility":"business"}).status_code,200)
        self.assertEqual(self.request_json(self.client,"put",f"{base}/{shared_id}/roles/exporter",{
            "responsibility":"Shared trade operations","visibility":"business"}).status_code,200)
        importer=f"{base}/{contact_id}/roles/importer"
        exporter=f"{base}/{second_id}/roles/exporter"
        self.assertEqual(self.request_json(self.client,"put",importer,{
            "responsibility":"Procurement and sourcing","visibility":"public","is_primary":True}).status_code,200)
        self.assertEqual(self.request_json(self.client,"put",exporter,{
            "responsibility":"Export sales enquiries","visibility":"public","is_primary":True}).status_code,200)
        listed=self.client.get(base).json()["contacts"]
        self.assertEqual(len(listed),3)
        self.assertEqual({a["role"] for a in listed[0]["role_assignments"]}|{a["role"] for a in listed[1]["role_assignments"]},
                         {"importer","exporter"})
        shared_record=next(item for item in listed if item["full_name"]=="Omar Shared")
        self.assertEqual({a["role"] for a in shared_record["role_assignments"]},{"importer","exporter"})
        public=self.client.get(f"/api/businesses/{self.business_id}/supplier-profile")
        self.assertEqual(public.status_code,200,public.content)
        self.assertEqual(public.json()["supplier"]["contact_email"],"bilal@example.test")
        self.assertEqual(self.request_json(self.client,"patch",f"{base}/{second_id}",{
            "status":"inactive"}).status_code,200)
        hidden=self.client.get(f"/api/businesses/{self.business_id}/supplier-profile")
        self.assertEqual(hidden.status_code,200,hidden.content)
        self.assertIsNone(hidden.json()["supplier"]["contact_email"])
        self.assertIsNone(hidden.json()["supplier"]["contact_phone"])

    def test_contact_assignment_is_tenant_scoped_and_inactivation_preserves_record(self):
        base=f"/api/businesses/{self.business_id}/contacts"
        created=self.request_json(self.client,"post",base,{
            "full_name":"Sara Malik","email":"sara@example.test"})
        self.assertEqual(created.status_code,201,created.content)
        contact_id=created.json()["contact"]["id"]
        path=f"{base}/{contact_id}"
        self.assertEqual(self.outsider.get(base).status_code,404)
        self.assertEqual(self.request_json(self.outsider,"patch",path,{"full_name":"Intruder"}).status_code,404)
        inactive=self.request_json(self.client,"patch",path,{"status":"inactive"})
        self.assertEqual(inactive.status_code,200,inactive.content)
        self.assertEqual(inactive.json()["contact"]["status"],"inactive")
        self.assertEqual(len(self.client.get(base).json()["contacts"]),1)

    def test_internal_contacts_are_hidden_from_regular_business_members(self):
        base=f"/api/businesses/{self.business_id}/contacts"
        internal=self.request_json(self.client,"post",base,{
            "full_name":"Internal Only","email":"internal@example.test"})
        self.assertEqual(internal.status_code,201,internal.content)
        internal_id=internal.json()["contact"]["id"]
        self.assertEqual(self.request_json(self.client,"put",f"{base}/{internal_id}/roles/importer",{
            "responsibility":"Internal sourcing","visibility":"internal"}).status_code,200)
        shared=self.request_json(self.client,"post",base,{
            "full_name":"Team Contact","email":"team@example.test"})
        self.assertEqual(shared.status_code,201,shared.content)
        shared_id=shared.json()["contact"]["id"]
        self.assertEqual(self.request_json(self.client,"put",f"{base}/{shared_id}/roles/importer",{
            "responsibility":"Team procurement","visibility":"business"}).status_code,200)
        self.assertEqual(len(self.client.get(base).json()["contacts"]),2)
        visible=self.viewer.get(base)
        self.assertEqual(visible.status_code,200,visible.content)
        self.assertEqual([c["full_name"] for c in visible.json()["contacts"]],["Team Contact"])

    def test_importer_and_exporter_lifecycles_are_independent(self):
        importer=f"/api/businesses/{self.business_id}/importer-profile"
        supplier=f"/api/businesses/{self.business_id}/supplier-profile"
        self.request_json(self.client,"put",importer,{"profile_status":"suspended"})
        with connection.cursor() as c:
            c.execute("SELECT status FROM impex_business_trade_role WHERE business_id=%s AND role='supplier'",[self.business_id])
            self.assertEqual(c.fetchone()[0],"active")
        self.request_json(self.client,"put",importer,{"profile_status":"active"})
        self.request_json(self.client,"put",supplier,{"publication_status":"suspended"})
        with connection.cursor() as c:
            c.execute("SELECT status FROM impex_business_trade_role WHERE business_id=%s AND role='importer'",[self.business_id])
            self.assertEqual(c.fetchone()[0],"active")

    def test_authorized_member_can_read_unpublished_supplier_profile(self):
        supplier=f"/api/businesses/{self.business_id}/supplier-profile"
        self.request_json(self.client,"put",supplier,{"publication_status":"draft"})
        own=self.client.get(supplier)
        self.assertEqual(own.status_code,200,own.content)
        self.assertEqual(own.json()["supplier"]["publication_status"],"draft")
        self.assertEqual(self.outsider.get(supplier).status_code,404)

    def test_invalid_contact_and_role_assignment_inputs_are_rejected(self):
        base=f"/api/businesses/{self.business_id}/contacts"
        bad=self.request_json(self.client,"post",base,{"full_name":"No Contact Details"})
        self.assertEqual(bad.status_code,400)
        good=self.request_json(self.client,"post",base,{"full_name":"Omar","phone":"+923001112233"})
        self.assertEqual(good.status_code,201)
        contact_id=good.json()["contact"]["id"]
        bad_role=self.request_json(self.client,"put",f"{base}/{contact_id}/roles/agent",{
            "responsibility":"Unknown"})
        self.assertEqual(bad_role.status_code,400)
        no_profile=self.request_json(self.client,"put",f"{base}/{contact_id}/roles/importer",{
            "responsibility":"Procurement"})
        self.assertEqual(no_profile.status_code,200)


if __name__ == "__main__":
    unittest.main()
