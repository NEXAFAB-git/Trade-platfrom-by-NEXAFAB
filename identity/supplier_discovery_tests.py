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
from django.db import connection
from django.test import Client

from .security import hash_secret


class SupplierDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.user_id=str(uuid.uuid4())
        self.outsider_id=str(uuid.uuid4())
        self.buyer_id=str(uuid.uuid4())
        self.supplier_id=str(uuid.uuid4())
        self.product_id=str(uuid.uuid4())
        self.listing_id=str(uuid.uuid4())
        self.offer_id=str(uuid.uuid4())
        self.session="discovery-"+uuid.uuid4().hex
        self.outsider_session="discovery-outsider-"+uuid.uuid4().hex
        self.client=Client()
        self.outsider=Client()
        self.ip="10.88.19.12"
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.user_id,f"discovery-{uuid.uuid4().hex}@example.test",
                 self.outsider_id,f"discovery-outsider-{uuid.uuid4().hex}@example.test"])
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s),
                          (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session),self.ip,
                 str(uuid.uuid4()),self.outsider_id,hash_secret(self.outsider_session),self.ip])
            c.execute(
                """INSERT INTO impex_buyer_business (id,name,country_code,status,created_by_actor_id)
                   VALUES (%s,'Discovery Buyer','PK','active',%s),
                          (%s,'Punjab Towel Manufacturer','PK','active',%s)""",
                [self.buyer_id,self.user_id,self.supplier_id,self.user_id])
            c.execute("UPDATE impex_buyer_business SET verification_status='approved' WHERE id=%s",[self.supplier_id])
            c.execute(
                """INSERT INTO impex_buyer_membership (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.buyer_id,self.user_id])
            c.execute(
                """INSERT INTO impex_business_trade_role (id,business_id,role,status)
                   VALUES (%s,%s,'supplier','active')""",[str(uuid.uuid4()),self.supplier_id])
            c.execute(
                """INSERT INTO impex_supplier_profile
                   (business_id,public_name,description,supplier_type,website,city,region,country_code,
                    capabilities,certifications,publication_status)
                   VALUES (%s,'Punjab Towel Works','Cotton towel manufacturer','manufacturer',
                           'https://supplier.example.test','Faisalabad','Punjab','PK',
                           '["cotton towels","OEM","terry fabric"]'::jsonb,
                           '["OEKO-TEX","ISO 9001"]'::jsonb,'published')""",[self.supplier_id])
            c.execute("INSERT INTO impex_product (id,name,is_active) VALUES (%s,'Cotton towel',true)",[self.product_id])
            c.execute(
                """INSERT INTO impex_supplier_listing
                   (id,supplier_business_id,product_id,sku,status,publication_status,title,
                    origin_country,is_manufacturer,manufacturer_name)
                   VALUES (%s,%s,%s,'DISC-TOWEL-01','active','published','500 GSM Cotton Towel',
                           'PK',true,'Punjab Towel Works')""",
                [self.listing_id,self.supplier_id,self.product_id])
            c.execute(
                """INSERT INTO impex_offer_price
                   (id,supplier_listing_id,currency,unit_price,unit,min_quantity,source_status)
                   VALUES (%s,%s,'CHF',4.25,'piece',100,'verified')""",
                [self.offer_id,self.listing_id])
        self.client.cookies[settings.SESSION_COOKIE_NAME]=self.session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME]=self.outsider_session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_offer_price WHERE id=%s",[self.offer_id])
            c.execute("DELETE FROM impex_supplier_listing WHERE id=%s",[self.listing_id])
            c.execute("DELETE FROM impex_product WHERE id=%s",[self.product_id])
            c.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s",[self.supplier_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s",[self.supplier_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.buyer_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=ANY(%s)",[[self.buyer_id,self.supplier_id]])
            c.execute("DELETE FROM impex_auth_session WHERE user_id=ANY(%s)",[[self.user_id,self.outsider_id]])
            c.execute("DELETE FROM impex_user WHERE id=ANY(%s)",[[self.user_id,self.outsider_id]])

    def test_discovery_filters_verified_manufacturers_by_product_origin_and_certification(self):
        response=self.client.get(
            f"/api/businesses/{self.buyer_id}/supplier-discovery",
            {"manufacturer_only":"true","product_id":self.product_id,"origin_country":"PK",
             "certification":"OEKO-TEX","capability":"OEM","page":"1","page_size":"10"})
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()["pagination"]["total"],1)
        supplier=response.json()["suppliers"][0]
        self.assertEqual(supplier["business_id"],self.supplier_id)
        self.assertEqual(supplier["supplier_type"],"manufacturer")
        self.assertIn("Company verification approved",supplier["match_reasons"])
        self.assertEqual(supplier["matching_listings"][0]["product_name"],"Cotton towel")
        self.assertTrue(supplier["matching_listings"][0]["manufacturer_declared"])
        self.assertEqual(supplier["matching_listings"][0]["current_offer"]["currency"],"CHF")

    def test_manufacturer_false_filter_excludes_manufacturer_profiles(self):
        response=self.client.get(
            f"/api/businesses/{self.buyer_id}/supplier-discovery",{"manufacturer_only":"false"})
        self.assertEqual(response.status_code,200,response.content)
        self.assertTrue(all(
            supplier["supplier_type"] != "manufacturer" and not supplier["manufacturer_declared"]
            for supplier in response.json()["suppliers"]
        ))
        self.assertNotIn(self.supplier_id,{supplier["business_id"] for supplier in response.json()["suppliers"]})

    def test_discovery_requires_membership_and_valid_filter_values(self):
        anonymous=Client().get(f"/api/businesses/{self.buyer_id}/supplier-discovery")
        self.assertEqual(anonymous.status_code,401)
        outsider=self.outsider.get(f"/api/businesses/{self.buyer_id}/supplier-discovery")
        self.assertEqual(outsider.status_code,404)
        invalid=self.client.get(f"/api/businesses/{self.buyer_id}/supplier-discovery",{"manufacturer_only":"yes"})
        self.assertEqual(invalid.status_code,400)
