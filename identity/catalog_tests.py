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


class CatalogMarketplaceTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        if connection.settings_dict.get("NAME", "").startswith("impex_test"):
            with connection.cursor() as cleanup:
                cleanup.execute(
                    "UPDATE impex_supplier_candidate SET linked_supplier_business_id=NULL "
                    "WHERE linked_supplier_business_id IN "
                    "(SELECT id FROM impex_buyer_business WHERE name IN ('Punjab Ceramics Works','RFQ Supplier'))"
                )
                cleanup.execute(
                    "DELETE FROM impex_supplier_profile WHERE business_id IN "
                    "(SELECT id FROM impex_buyer_business WHERE name IN ('Punjab Ceramics Works','RFQ Supplier'))"
                )
                cleanup.execute(
                    "DELETE FROM impex_business_trade_role WHERE business_id IN "
                    "(SELECT id FROM impex_buyer_business WHERE name IN ('Punjab Ceramics Works','RFQ Supplier'))"
                )
        self.user_id = str(uuid.uuid4())
        self.business_id = str(uuid.uuid4())
        self.session = "catalog-session-" + uuid.uuid4().hex
        self.ip = "10.90.80.70"
        self.category_id = str(uuid.uuid4())
        self.hs_code_id = str(uuid.uuid4())
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now())""",
                [self.user_id, f"catalog-{uuid.uuid4().hex}@example.test"],
            )
            cursor.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()), self.user_id, hash_secret(self.session), self.ip],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,legal_name,country_code,status,created_by_actor_id,verification_status)
                   VALUES (%s,'Catalog Test Supplier','Catalog Test Supplier Ltd','PK','active',%s,'not_submitted')""",
                [self.business_id, self.user_id],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()), self.business_id, self.user_id],
            )
            cursor.execute(
                """INSERT INTO impex_product_category (id,code,name)
                   VALUES (%s,'TEST-TEXTILES','Test Textiles')""",
                [self.category_id],
            )
            cursor.execute(
                """INSERT INTO impex_hs_code
                   (id,nomenclature,nomenclature_version,code,description,jurisdiction_country)
                   VALUES (%s,'HS','2022','630260','Toilet linen and kitchen linen','PK')""",
                [self.hs_code_id],
            )
        self.client.cookies[settings.SESSION_COOKIE_NAME] = self.session

    def tearDown(self):
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM impex_offer_price WHERE supplier_listing_id IN (SELECT id FROM impex_supplier_listing WHERE supplier_business_id=%s)", [self.business_id])
            cursor.execute("DELETE FROM impex_supplier_listing WHERE supplier_business_id=%s", [self.business_id])
            cursor.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s", [self.business_id])
            cursor.execute("DELETE FROM impex_business_trade_role WHERE business_id=%s", [self.business_id])
            cursor.execute("DELETE FROM impex_product WHERE created_by_business_id=%s", [self.business_id])
            cursor.execute("DELETE FROM impex_product_category WHERE id=%s", [self.category_id])
            cursor.execute("DELETE FROM impex_hs_code WHERE id=%s", [self.hs_code_id])
            cursor.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s", [self.business_id])
            cursor.execute("DELETE FROM impex_buyer_business WHERE id=%s", [self.business_id])
            cursor.execute("DELETE FROM impex_auth_session WHERE user_id=%s", [self.user_id])
            cursor.execute("DELETE FROM impex_user WHERE id=%s", [self.user_id])

    def post_json(self, path, payload):
        return self.client.post(path, data=json.dumps(payload), content_type="application/json", REMOTE_ADDR=self.ip)

    def test_categories_and_versioned_hs_codes_are_discoverable(self):
        categories = self.client.get("/api/catalog/categories")
        self.assertEqual(categories.status_code, 200)
        self.assertEqual(categories.json()["categories"][0]["code"], "TEST-TEXTILES")
        codes = self.client.get("/api/catalog/hs-codes?country=PK&version=2022")
        self.assertEqual(codes.status_code, 200)
        self.assertEqual(codes.json()["hs_codes"][0]["code"], "630260")

    def test_product_create_and_public_search_use_normalized_references(self):
        with connection.cursor() as cursor:
            cursor.execute("UPDATE impex_buyer_business SET verification_status='approved' WHERE id=%s", [self.business_id])
        created = self.post_json("/api/catalog/products", {
            "business_id": self.business_id, "name": "Cotton Kitchen Towel",
            "description": "Woven cotton kitchen towel", "category_id": self.category_id,
            "hs_code_id": self.hs_code_id, "attributes": {"gsm": 500},
        })
        self.assertEqual(created.status_code, 201, created.content)
        result = self.client.get("/api/catalog/products?q=Kitchen")
        self.assertEqual(result.status_code, 200)
        product = result.json()["products"][0]
        self.assertEqual(product["category"]["id"], self.category_id)
        self.assertEqual(product["hs_code"]["code"], "630260")
        self.assertEqual(product["attributes"]["gsm"], 500)

    def test_supplier_cannot_publish_before_company_verification(self):
        malformed_type = self.client.put(
            f"/api/businesses/{self.business_id}/supplier-profile",
            data=json.dumps({"supplier_type": []}),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(malformed_type.status_code, 400)
        malformed_publication = self.client.put(
            f"/api/businesses/{self.business_id}/supplier-profile",
            data=json.dumps({"publication_status": []}),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(malformed_publication.status_code, 400)
        response = self.client.put(
            f"/api/businesses/{self.business_id}/supplier-profile",
            data=json.dumps({"public_name": "Test Supplier", "publication_status": "published"}),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(self.client.get("/api/catalog/suppliers").json()["suppliers"], [])

    def test_verified_supplier_profile_listing_and_offer_are_public(self):
        with connection.cursor() as cursor:
            cursor.execute("UPDATE impex_buyer_business SET verification_status='approved' WHERE id=%s", [self.business_id])
        profile = self.client.put(
            f"/api/businesses/{self.business_id}/supplier-profile",
            data=json.dumps({
                "public_name": "Gujranwala Textiles", "supplier_type": "manufacturer",
                "city": "Gujranwala", "capabilities": ["cotton towels"],
                "publication_status": "published",
            }),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(profile.status_code, 200, profile.content)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM impex_business_trade_role WHERE business_id=%s AND role='supplier'",
                [self.business_id],
            )
            self.assertEqual(cursor.fetchone()[0], "active")
        product = self.post_json("/api/catalog/products", {
            "business_id": self.business_id, "name": "500 GSM Cotton Towel",
            "category_id": self.category_id, "hs_code_id": self.hs_code_id,
        })
        self.assertEqual(product.status_code, 201, product.content)
        invalid_listing = self.post_json(f"/api/businesses/{self.business_id}/supplier-listings", {
            "product_id": product.json()["product_id"], "sku": "TOWEL-OVERFLOW",
            "offer_price": {"currency": "USD", "unit_price": "1000000000000",
                            "unit": "piece", "min_quantity": "1"},
        })
        self.assertEqual(invalid_listing.status_code, 400, invalid_listing.content)
        listing = self.post_json(f"/api/businesses/{self.business_id}/supplier-listings", {
            "product_id": product.json()["product_id"], "sku": "TOWEL-500-WHT",
            "origin_country": "PK", "lead_time_days": 14,
            "publication_status": "published",
            "offer_price": {"currency": "USD", "unit_price": "2.75",
                            "unit": "piece", "min_quantity": "500"},
        })
        self.assertEqual(listing.status_code, 201, listing.content)
        listing_id = listing.json()["listing_id"]
        added_offer = self.post_json(
            f"/api/businesses/{self.business_id}/supplier-listings/{listing_id}/offers",
            {"currency": "USD", "unit_price": "2.50", "unit": "piece", "min_quantity": "1000"},
        )
        self.assertEqual(added_offer.status_code, 201, added_offer.content)
        invalid_offer = self.post_json(
            f"/api/businesses/{self.business_id}/supplier-listings/{listing_id}/offers",
            {"currency": "USD", "unit_price": "1000000000000", "unit": "piece", "min_quantity": "1"},
        )
        self.assertEqual(invalid_offer.status_code, 400, invalid_offer.content)
        offers = self.client.get(f"/api/businesses/{self.business_id}/supplier-listings/{listing_id}/offers")
        self.assertEqual(offers.status_code, 200, offers.content)
        self.assertEqual(len(offers.json()["offers"]), 2)
        updated = self.client.patch(
            f"/api/businesses/{self.business_id}/supplier-listings/{listing_id}",
            data=json.dumps({"title": "500 GSM export towel"}),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        suppliers = self.client.get("/api/catalog/suppliers?country=PK")
        self.assertEqual(suppliers.status_code, 200)
        self.assertEqual(suppliers.json()["suppliers"][0]["name"], "Gujranwala Textiles")
        public_listings = self.client.get(f"/api/catalog/suppliers/{self.business_id}/listings")
        self.assertEqual(public_listings.status_code, 200, public_listings.content)
        self.assertEqual(public_listings.json()["listings"][0]["offer_price"]["currency"], "USD")
        self.assertEqual(public_listings.json()["listings"][0]["offer_price"]["min_quantity"], "1000.000000")
        suspended = self.client.put(
            f"/api/businesses/{self.business_id}/supplier-profile",
            data=json.dumps({"publication_status": "suspended"}),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(suspended.status_code, 200, suspended.content)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM impex_business_trade_role WHERE business_id=%s AND role='supplier'",
                [self.business_id],
            )
            self.assertEqual(cursor.fetchone()[0], "suspended")
        self.assertEqual(self.client.get("/api/catalog/suppliers?country=PK").json()["suppliers"], [])

    def test_anonymous_user_cannot_create_product(self):
        anonymous = Client()
        response = anonymous.post(
            "/api/catalog/products",
            data=json.dumps({"business_id": self.business_id, "name": "Unauthorized"}),
            content_type="application/json", REMOTE_ADDR=self.ip,
        )
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
