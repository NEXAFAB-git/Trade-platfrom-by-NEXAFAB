from __future__ import annotations

import json
import os
import unittest
import uuid
from datetime import date, timedelta
from decimal import Decimal

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE", "false")
import django
django.setup()

from django.conf import settings
from django.db import connection, transaction, DatabaseError
from django.test import Client

from .security import hash_secret


class RFQWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.buyer_user = str(uuid.uuid4())
        self.supplier_user = str(uuid.uuid4())
        self.buyer_id = str(uuid.uuid4())
        self.supplier_id = str(uuid.uuid4())
        self.product_id = str(uuid.uuid4())
        self.listing_id = str(uuid.uuid4())
        self.offer_id = str(uuid.uuid4())
        self.buyer_session = "rfq-buyer-" + uuid.uuid4().hex
        self.supplier_session = "rfq-supplier-" + uuid.uuid4().hex
        self.buyer = Client()
        self.supplier = Client()
        self.outsider = Client()
        self.ip = "10.94.21.8"
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.buyer_user,f"rfq-buyer-{uuid.uuid4().hex}@example.test",
                 self.supplier_user,f"rfq-supplier-{uuid.uuid4().hex}@example.test"])
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s),
                          (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()),self.buyer_user,hash_secret(self.buyer_session),self.ip,
                 str(uuid.uuid4()),self.supplier_user,hash_secret(self.supplier_session),self.ip])
            for bid, name, actor in ((self.buyer_id,"RFQ Buyer",self.buyer_user),(self.supplier_id,"RFQ Supplier",self.supplier_user)):
                c.execute(
                    """INSERT INTO impex_buyer_business (id,name,country_code,status,created_by_actor_id)
                       VALUES (%s,%s,'PK','active',%s)""",[bid,name,actor])
                c.execute("UPDATE impex_buyer_business SET verification_status='approved' WHERE id=%s",[bid])
                c.execute(
                    """INSERT INTO impex_buyer_membership (id,business_id,actor_id,role,status,member_number)
                       VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                    [str(uuid.uuid4()),bid,actor])
            c.execute(
                "INSERT INTO impex_business_trade_role (id,business_id,role,status) VALUES (%s,%s,'importer','active')",
                [str(uuid.uuid4()),self.buyer_id])
            c.execute(
                "INSERT INTO impex_business_trade_role (id,business_id,role,status) VALUES (%s,%s,'supplier','active')",
                [str(uuid.uuid4()),self.supplier_id])
            c.execute(
                """INSERT INTO impex_supplier_profile (business_id,country_code,publication_status)
                   VALUES (%s,'PK','published')""",[self.supplier_id])
            c.execute(
                """INSERT INTO impex_product (id,name,is_active) VALUES (%s,'Cotton towel',true)""",
                [self.product_id])
            c.execute(
                """INSERT INTO impex_supplier_listing
                   (id,supplier_business_id,product_id,sku,status,publication_status)
                   VALUES (%s,%s,%s,'TOWEL-001','active','published')""",
                [self.listing_id,self.supplier_id,self.product_id])
            c.execute(
                """INSERT INTO impex_offer_price
                   (id,supplier_listing_id,currency,unit_price,unit,min_quantity,source_status)
                   VALUES (%s,%s,'USD',2.50,'piece',100,'verified')""",
                [self.offer_id,self.listing_id])
        self.buyer.cookies[settings.SESSION_COOKIE_NAME] = self.buyer_session
        self.supplier.cookies[settings.SESSION_COOKIE_NAME] = self.supplier_session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("""SELECT 1 FROM impex_trade_order o
                          JOIN impex_trade_order_group g ON g.id=o.trade_order_group_id
                          WHERE g.buyer_business_id=%s LIMIT 1""",[self.buyer_id])
            if c.fetchone():
                # Preserve immutable accepted-order history, but keep this synthetic
                # supplier out of the public marketplace for later tests in the same DB.
                c.execute("UPDATE impex_supplier_profile SET publication_status='suspended' WHERE business_id=%s", [self.supplier_id])
                c.execute("UPDATE impex_business_trade_role SET status='suspended' WHERE business_id=%s AND role='supplier'", [self.supplier_id])
                return
            c.execute("DELETE FROM impex_audit_event WHERE business_id=ANY(%s)",[[self.buyer_id,self.supplier_id]])
            c.execute("""DELETE FROM impex_trade_order_event WHERE trade_order_id IN
                          (SELECT o.id FROM impex_trade_order o JOIN impex_trade_order_group g
                           ON g.id=o.trade_order_group_id WHERE g.buyer_business_id=%s)""",[self.buyer_id])
            c.execute("""DELETE FROM impex_trade_order_item WHERE trade_order_id IN
                          (SELECT o.id FROM impex_trade_order o JOIN impex_trade_order_group g
                           ON g.id=o.trade_order_group_id WHERE g.buyer_business_id=%s)""",[self.buyer_id])
            c.execute("""DELETE FROM impex_trade_order WHERE trade_order_group_id IN
                          (SELECT id FROM impex_trade_order_group WHERE buyer_business_id=%s)""",[self.buyer_id])
            c.execute("DELETE FROM impex_trade_order_group WHERE rfq_id IN (SELECT id FROM impex_rfq WHERE buyer_business_id=%s)",[self.buyer_id])
            c.execute("DELETE FROM impex_supplier_quote WHERE rfq_id IN (SELECT id FROM impex_rfq WHERE buyer_business_id=%s)",[self.buyer_id])
            c.execute("DELETE FROM impex_rfq WHERE buyer_business_id=%s",[self.buyer_id])
            c.execute("DELETE FROM impex_offer_price WHERE id=%s",[self.offer_id])
            c.execute("DELETE FROM impex_supplier_listing WHERE id=%s",[self.listing_id])
            c.execute("DELETE FROM impex_product WHERE id=%s",[self.product_id])
            c.execute("DELETE FROM impex_supplier_profile WHERE business_id=%s",[self.supplier_id])
            c.execute("DELETE FROM impex_business_trade_role WHERE business_id=ANY(%s)",[[self.buyer_id,self.supplier_id]])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=ANY(%s)",[[self.buyer_id,self.supplier_id]])
            c.execute("DELETE FROM impex_buyer_business WHERE id=ANY(%s)",[[self.buyer_id,self.supplier_id]])
            c.execute("DELETE FROM impex_auth_session WHERE user_id=ANY(%s)",[[self.buyer_user,self.supplier_user]])
            c.execute("DELETE FROM impex_user WHERE id=ANY(%s)",[[self.buyer_user,self.supplier_user]])

    def post_json(self, client, path, payload):
        return client.post(path,data=json.dumps(payload),content_type="application/json",REMOTE_ADDR=self.ip)

    def create_rfq(self):
        return self.post_json(self.buyer,f"/api/businesses/{self.buyer_id}/rfqs",{
            "destination_country":"CH",
            "requested_delivery_date":(date.today()+timedelta(days=60)).isoformat(),
            "buyer_details":{"incoterm":"FOB"},
            "supplier_business_ids":[self.supplier_id],
            "items":[{"product_id":self.product_id,"quantity":"500","unit":"piece",
                      "specifications":{"gsm":500,"material":"cotton"}}],
        })

    def test_buyer_creates_private_rfq_and_supplier_sees_only_invitation(self):
        created=self.create_rfq()
        self.assertEqual(created.status_code,201,created.content)
        rfq_id=created.json()["rfq"]["id"]
        self.assertEqual(len(created.json()["rfq"]["items"]),1)
        listed=self.buyer.get(f"/api/businesses/{self.buyer_id}/rfqs")
        self.assertEqual(listed.status_code,200)
        self.assertEqual(listed.json()["pagination"]["total"],1)
        invitations=self.supplier.get(f"/api/businesses/{self.supplier_id}/rfq-invitations")
        self.assertEqual(invitations.status_code,200)
        self.assertEqual(invitations.json()["pagination"]["total"],1)
        self.assertEqual(invitations.json()["invitations"][0]["rfq_id"],rfq_id)
        detail=self.supplier.get(f"/api/businesses/{self.supplier_id}/rfq-invitations/{rfq_id}")
        self.assertEqual(detail.status_code,200,detail.content)
        self.assertEqual(detail.json()["rfq"]["items"][0]["specifications"]["gsm"],500)
        self.assertEqual(self.outsider.get(f"/api/businesses/{self.buyer_id}/rfqs").status_code,401)

    def test_invited_supplier_submits_quote_and_buyer_can_review_it(self):
        created=self.create_rfq()
        self.assertEqual(created.status_code,201,created.content)
        rfq_id=created.json()["rfq"]["id"]
        item_id=created.json()["rfq"]["items"][0]["id"]
        validity=(date.today()+timedelta(days=30)).isoformat()
        quote=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes",{
            "items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
                      "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.35",
                      "unit":"piece","quantity":"500","validity_date":validity,
                      "delivery_terms":"FOB Karachi"}]})
        self.assertEqual(quote.status_code,201,quote.content)
        quotes=self.buyer.get(f"/api/businesses/{self.buyer_id}/rfqs/{rfq_id}/quotes")
        self.assertEqual(quotes.status_code,200,quotes.content)
        self.assertEqual(len(quotes.json()["quotes"]),1)
        self.assertEqual(Decimal(quotes.json()["quotes"][0]["items"][0]["unit_price"]),Decimal("2.35"))
        supplier_quotes=self.supplier.get(f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes")
        self.assertEqual(supplier_quotes.status_code,200,supplier_quotes.content)
        self.assertEqual(len(supplier_quotes.json()["quotes"]),1)
        duplicate=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes",{
            "items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
                      "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.35",
                      "unit":"piece","quantity":"500","validity_date":validity,
                      "delivery_terms":"FOB Karachi"}]})
        self.assertEqual(duplicate.status_code,409)

    def test_buyer_accepts_quote_into_immutable_order_snapshot(self):
        created=self.create_rfq()
        self.assertEqual(created.status_code,201,created.content)
        rfq_id=created.json()["rfq"]["id"]
        item_id=created.json()["rfq"]["items"][0]["id"]
        validity=(date.today()+timedelta(days=30)).isoformat()
        quote=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes",{
            "items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
                      "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.35",
                      "unit":"piece","quantity":"500","validity_date":validity,
                      "delivery_terms":"FOB Karachi"}]})
        self.assertEqual(quote.status_code,201,quote.content)
        quote_id=quote.json()["quote"]["id"]
        accepted=self.post_json(self.buyer,
            f"/api/businesses/{self.buyer_id}/rfqs/{rfq_id}/quotes/{quote_id}/accept",{})
        self.assertEqual(accepted.status_code,201,accepted.content)
        group_id=accepted.json()["trade_order_group_id"]
        order_id=accepted.json()["trade_order_id"]
        self.assertTrue(accepted.json()["external_reference"].startswith("IMX-"))
        with connection.cursor() as c:
            c.execute("SELECT status,accepted_quote_snapshot FROM impex_trade_order_group WHERE id=%s",[group_id])
            status,snapshot=c.fetchone()
            if isinstance(snapshot,str):
                snapshot=json.loads(snapshot)
            self.assertEqual(status,"accepted")
            self.assertEqual(snapshot["quote_id"],quote_id)
            self.assertEqual(snapshot["items"][0]["unit_price"],"2.350000")
            c.execute("SELECT status FROM impex_supplier_quote WHERE id=%s",[quote_id])
            self.assertEqual(c.fetchone()[0],"accepted")
            c.execute("SELECT status FROM impex_rfq WHERE id=%s",[rfq_id])
            self.assertEqual(c.fetchone()[0],"awarded")
            c.execute("SELECT status,saleor_order_id,saleor_warehouse_id FROM impex_trade_order WHERE id=%s",[order_id])
            self.assertEqual(c.fetchone(),("accepted",None,None))
            c.execute("SELECT currency,unit_price,quantity FROM impex_trade_order_item WHERE trade_order_id=%s",[order_id])
            self.assertEqual(c.fetchone(),("USD",Decimal("2.350000"),Decimal("500.000000")))
            c.execute("SELECT event_type,to_status FROM impex_trade_order_event WHERE trade_order_id=%s",[order_id])
            self.assertEqual(c.fetchone(),("order_created","accepted"))
        buyer_orders=self.buyer.get(f"/api/businesses/{self.buyer_id}/orders")
        self.assertEqual(buyer_orders.status_code,200,buyer_orders.content)
        self.assertEqual(buyer_orders.json()["pagination"]["total"],1)
        supplier_detail=self.supplier.get(f"/api/businesses/{self.supplier_id}/orders/{order_id}")
        self.assertEqual(supplier_detail.status_code,200,supplier_detail.content)
        self.assertEqual(len(supplier_detail.json()["items"]),1)
        shipment_response=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/orders/{order_id}/shipments",{
                "containers":["MSCU1234567"],"carrier_scac":"MSCU",
                "bill_of_lading":"BOL-IMPEX-001","origin_unlocode":"PKKHI",
                "destination_unlocode":"CHGVA","origin_country":"PK","destination_country":"CH"})
        self.assertEqual(shipment_response.status_code,201,shipment_response.content)
        shipment_id=shipment_response.json()["shipment"]["id"]
        self.assertEqual(shipment_response.json()["tracking_mode"],"manual")
        callback_token="vizion-callback-"+uuid.uuid4().hex
        subscription_id=str(uuid.uuid4())
        external_reference="vizion-ref-"+uuid.uuid4().hex
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_shipment_provider_subscription
                   (id,shipment_id,container_id,provider,external_reference_id,organization_id,
                    callback_token_hash,status)
                   VALUES (%s,%s,'MSCU1234567','vizion',%s,'vizion-org',%s,'subscribed')""",
                [subscription_id,shipment_id,external_reference,hash_secret(callback_token)])
        webhook_payload={
            "id":"vizion-update-"+uuid.uuid4().hex,"reference_id":external_reference,
            "organization_id":"vizion-org",
            "payload":{"milestones":[{
                "timestamp":"2026-12-29T11:00:00Z","description":"Loaded on vessel at origin port",
                "raw_description":"Loaded","planned":False,"vessel":"IMPEX TEST VESSEL",
                "vessel_imo":"1234567","source":"carrier","location":{"name":"Karachi"}
            }],"origin_port":{"unlocode":"PKKHI"},"destination_port":{"unlocode":"CHGVA"}}
        }
        webhook=Client().post(
            f"/api/webhooks/vizion/{callback_token}",data=json.dumps(webhook_payload),
            content_type="application/json")
        self.assertEqual(webhook.status_code,200,webhook.content)
        duplicate=Client().post(
            f"/api/webhooks/vizion/{callback_token}",data=json.dumps(webhook_payload),
            content_type="application/json")
        self.assertEqual(duplicate.status_code,200,duplicate.content)
        self.assertTrue(duplicate.json()["duplicate"])
        with connection.cursor() as c:
            c.execute("SELECT count(*) FROM impex_shipment_event WHERE shipment_id=%s AND provider='vizion'",[shipment_id])
            self.assertEqual(c.fetchone()[0],1)
        departed=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/shipments/{shipment_id}/events",{
                "event_type":"vessel_departed","description":"Vessel departed origin port",
                "status_after":"in_transit","occurred_at":"2026-12-29T12:00:00Z",
                "vessel_name":"IMPEX TEST VESSEL","vessel_imo":"1234567"})
        self.assertEqual(departed.status_code,201,departed.content)
        planned=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/shipments/{shipment_id}/events",{
                "event_type":"vessel_arrived","description":"Estimated vessel arrival at destination",
                "status_after":"arrived","planned":True,"occurred_at":"2027-01-05T12:00:00Z"})
        self.assertEqual(planned.status_code,201,planned.content)
        revised_eta=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/shipments/{shipment_id}/events",{
                "event_type":"vessel_arrived","description":"Revised estimated vessel arrival",
                "planned":True,"occurred_at":"2027-01-04T12:00:00Z"})
        self.assertEqual(revised_eta.status_code,201,revised_eta.content)
        detail=self.buyer.get(f"/api/businesses/{self.buyer_id}/shipments/{shipment_id}")
        self.assertEqual(detail.status_code,200,detail.content)
        self.assertEqual(detail.json()["shipment"]["status"],"in_transit")
        self.assertEqual(detail.json()["shipment"]["eta"],"2027-01-04T12:00:00+00:00")
        arrived=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/shipments/{shipment_id}/events",{
                "event_type":"vessel_arrived","description":"Vessel arrived at destination port",
                "status_after":"arrived","occurred_at":"2027-01-04T08:00:00Z"})
        self.assertEqual(arrived.status_code,201,arrived.content)
        delivered=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/shipments/{shipment_id}/events",{
                "event_type":"delivered","description":"Container delivered to consignee",
                "status_after":"delivered","occurred_at":"2027-01-06T10:00:00Z"})
        self.assertEqual(delivered.status_code,201,delivered.content)
        active_shipments=self.buyer.get(f"/api/businesses/{self.buyer_id}/shipments",{"vessel_imo":"1234567"})
        self.assertEqual(active_shipments.status_code,200,active_shipments.content)
        self.assertEqual(active_shipments.json()["pagination"]["total"],0)
        shipment_history=self.buyer.get(
            f"/api/businesses/{self.buyer_id}/shipments",
            {"vessel_imo":"1234567","include_history":"true","date_from":"2027-01-04","date_to":"2027-01-06"})
        self.assertEqual(shipment_history.status_code,200,shipment_history.content)
        self.assertEqual(shipment_history.json()["pagination"]["total"],1)
        self.assertEqual(shipment_history.json()["shipments"][0]["status"],"delivered")
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("DELETE FROM impex_shipment_event WHERE shipment_id=%s",[shipment_id])
        acknowledged=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/orders/{order_id}/status",{"status":"acknowledged"})
        self.assertEqual(acknowledged.status_code,200,acknowledged.content)
        processing=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/orders/{order_id}/status",{"status":"processing"})
        self.assertEqual(processing.status_code,200,processing.content)
        fulfilled=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/orders/{order_id}/status",{"status":"fulfilled"})
        self.assertEqual(fulfilled.status_code,200,fulfilled.content)
        cancelled=self.post_json(self.buyer,f"/api/businesses/{self.buyer_id}/orders/{order_id}/status",{"status":"cancelled","note":"Too late"})
        self.assertEqual(cancelled.status_code,409,cancelled.content)
        buyer_detail=self.buyer.get(f"/api/businesses/{self.buyer_id}/orders/{order_id}")
        self.assertEqual(buyer_detail.status_code,200,buyer_detail.content)
        self.assertEqual(buyer_detail.json()["order"]["status"],"fulfilled")
        self.assertEqual(len(buyer_detail.json()["events"]),4)
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("DELETE FROM impex_trade_order_event WHERE trade_order_id=%s",[order_id])
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("UPDATE impex_trade_order_item SET quantity=1 WHERE trade_order_id=%s",[order_id])
        with self.assertRaises(DatabaseError):
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute("UPDATE impex_trade_order_group SET accepted_quote_snapshot='{}'::jsonb WHERE id=%s",[group_id])

    def test_supplier_can_submit_immutable_quote_revision_before_award(self):
        created=self.create_rfq()
        self.assertEqual(created.status_code,201,created.content)
        rfq_id=created.json()["rfq"]["id"]
        item_id=created.json()["rfq"]["items"][0]["id"]
        validity=(date.today()+timedelta(days=30)).isoformat()
        initial=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes",{
            "items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
                      "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.35",
                      "unit":"piece","quantity":"500","validity_date":validity,
                      "delivery_terms":"FOB Karachi"}]})
        self.assertEqual(initial.status_code,201,initial.content)
        first_id=initial.json()["quote"]["id"]
        revised=self.post_json(self.supplier,
            f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes/{first_id}/revisions",{
                "revision_note":"Updated freight and packing cost",
                "items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
                          "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.50",
                          "unit":"piece","quantity":"500","validity_date":validity,
                          "delivery_terms":"FOB Karachi"}]})
        self.assertEqual(revised.status_code,201,revised.content)
        second_id=revised.json()["quote"]["id"]
        self.assertEqual(revised.json()["quote"]["revision_number"],2)
        self.assertEqual(revised.json()["quote"]["supersedes_quote_id"],first_id)
        with connection.cursor() as c:
            c.execute("SELECT status,revision_number FROM impex_supplier_quote WHERE id=%s",[first_id])
            self.assertEqual(c.fetchone(),("superseded",1))
            c.execute("SELECT status,revision_number,supersedes_quote_id,revision_note FROM impex_supplier_quote WHERE id=%s",[second_id])
            self.assertEqual(c.fetchone(),("submitted",2,first_id,"Updated freight and packing cost"))
            c.execute("SELECT unit_price FROM impex_supplier_quote_item WHERE quote_id=%s",[second_id])
            self.assertEqual(c.fetchone()[0],Decimal("2.500000"))
        visible=self.buyer.get(f"/api/businesses/{self.buyer_id}/rfqs/{rfq_id}/quotes")
        self.assertEqual(visible.status_code,200,visible.content)
        self.assertEqual(len(visible.json()["quotes"]),2)
        accepted=self.post_json(self.buyer,
            f"/api/businesses/{self.buyer_id}/rfqs/{rfq_id}/quotes/{second_id}/accept",{})
        self.assertEqual(accepted.status_code,201,accepted.content)
        with connection.cursor() as c:
            c.execute("SELECT accepted_quote_snapshot FROM impex_trade_order_group WHERE id=%s",
                      [accepted.json()["trade_order_group_id"]])
            snapshot=c.fetchone()[0]
            if isinstance(snapshot,str):
                snapshot=json.loads(snapshot)
            self.assertEqual(snapshot["quote_revision_number"],2)
            self.assertEqual(snapshot["quote_revision_note"],"Updated freight and packing cost")
            self.assertEqual(snapshot["items"][0]["unit_price"],"2.500000")

    def test_expired_quote_cannot_be_accepted(self):
        created=self.create_rfq()
        self.assertEqual(created.status_code,201,created.content)
        rfq_id=created.json()["rfq"]["id"]
        item_id=created.json()["rfq"]["items"][0]["id"]
        quote=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes",{
            "items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
                      "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.35",
                      "unit":"piece","quantity":"500","validity_date":(date.today()+timedelta(days=30)).isoformat(),
                      "delivery_terms":"FOB Karachi"}]})
        self.assertEqual(quote.status_code,201,quote.content)
        quote_id=quote.json()["quote"]["id"]
        with connection.cursor() as c:
            c.execute("UPDATE impex_offer_price SET valid_until=%s WHERE id=%s",
                      [date.today()-timedelta(days=1),self.offer_id])
        accepted=self.post_json(self.buyer,
            f"/api/businesses/{self.buyer_id}/rfqs/{rfq_id}/quotes/{quote_id}/accept",{})
        self.assertEqual(accepted.status_code,409,accepted.content)
        self.assertEqual(self.buyer.get(f"/api/businesses/{self.buyer_id}/rfqs/{rfq_id}").json()["rfq"]["status"],"open")

    def test_supplier_cannot_quote_uninvited_or_mismatched_listing(self):
        created=self.create_rfq()
        self.assertEqual(created.status_code,201,created.content)
        rfq_id=created.json()["rfq"]["id"]
        path=f"/api/businesses/{self.supplier_id}/rfqs/{rfq_id}/quotes"
        declined=self.post_json(self.supplier,f"/api/businesses/{self.supplier_id}/rfq-invitations/{rfq_id}/response",{"action":"decline"})
        self.assertEqual(declined.status_code,200,declined.content)
        item_id=created.json()["rfq"]["items"][0]["id"]
        quote=self.post_json(self.supplier,path,{"items":[{"rfq_item_id":item_id,"supplier_listing_id":self.listing_id,
            "offer_price_id":self.offer_id,"currency":"USD","unit_price":"2.35","unit":"piece",
            "quantity":"500","validity_date":(date.today()+timedelta(days=30)).isoformat(),"delivery_terms":"FOB"}]})
        self.assertEqual(quote.status_code,404)
