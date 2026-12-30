from __future__ import annotations

import json
import os
import unittest
import uuid
from unittest.mock import patch

os.environ.setdefault("DJANGO_SETTINGS_MODULE","impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE","false")
import django
django.setup()

from django.db import connection, transaction
from django.test import Client

from .rfq_tests import RFQWorkflowTests
from .security import hash_secret


class ShipmentWebhookIdempotencyTests(unittest.TestCase):
    def setUp(self):
        self._fixture_atomic=transaction.atomic()
        self._fixture_atomic.__enter__()
        self.addCleanup(self._rollback_fixture)
        self.fixture=RFQWorkflowTests()
        self.fixture.setUp()
        self.webhook_client=Client()
        created=self.fixture.create_rfq()
        if created.status_code!=201:
            self.fail(f"Unable to create RFQ fixture: {created.content}")
        rfq_id=created.json()["rfq"]["id"]
        item_id=created.json()["rfq"]["items"][0]["id"]
        quote=self.fixture.post_json(self.fixture.supplier,
            f"/api/businesses/{self.fixture.supplier_id}/rfqs/{rfq_id}/quotes",{
                "items":[{
                    "rfq_item_id":item_id,"supplier_listing_id":self.fixture.listing_id,
                    "offer_price_id":self.fixture.offer_id,"currency":"USD","unit_price":"2.35",
                    "unit":"piece","quantity":"500","validity_date":"2099-12-31",
                    "delivery_terms":"FOB Karachi"
                }]
            })
        if quote.status_code!=201:
            self.fail(f"Unable to create quote fixture: {quote.content}")
        accepted=self.fixture.post_json(self.fixture.buyer,
            f"/api/businesses/{self.fixture.buyer_id}/rfqs/{rfq_id}/quotes/{quote.json()['quote']['id']}/accept",{})
        if accepted.status_code!=201:
            self.fail(f"Unable to create order fixture: {accepted.content}")
        self.order_id=accepted.json()["trade_order_id"]
        with patch.dict(os.environ,{"VIZION_API_KEY":""}):
            created_shipment=self.fixture.post_json(
                self.fixture.buyer,
                f"/api/businesses/{self.fixture.buyer_id}/orders/{self.order_id}/shipments",
                {"containers":["MSCU1234567"],"carrier_scac":"MSCU",
                 "origin_country":"CN","destination_country":"PK"})
        if created_shipment.status_code!=201:
            self.fail(f"Unable to create shipment fixture: {created_shipment.content}")
        self.shipment_id=created_shipment.json()["shipment"]["id"]
        self.callback_token=uuid.uuid4().hex+uuid.uuid4().hex
        self.reference_id="vizion-ref-"+uuid.uuid4().hex
        self.subscription_id=str(uuid.uuid4())
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_shipment_provider_subscription
                   (id,shipment_id,container_id,provider,external_reference_id,organization_id,
                    callback_token_hash,status)
                   VALUES (%s,%s,'MSCU1234567','vizion',%s,'org-test',%s,'subscribed')""",
                [self.subscription_id,self.shipment_id,self.reference_id,
                 hash_secret(self.callback_token)])

    def _rollback_fixture(self):
        # The fixture setup and test run inside one outer transaction.
        # Roll it back only after the test; never issue API calls after rollback,
        # because the fixture's user/session rows no longer exist.
        if connection.in_atomic_block:
            connection.set_rollback(True)
            self._fixture_atomic.__exit__(None, None, None)

    def _send_webhook(self,update_id):
        payload={
            "id":update_id,"reference_id":self.reference_id,"organization_id":"org-test",
            "payload":{
                "milestones":[{
                    "description":"Vessel departed origin port",
                    "timestamp":"2026-12-30T08:00:00Z",
                    "source":"provider-test"
                }]
            }
        }
        return self.webhook_client.post(
            f"/api/webhooks/vizion/{self.callback_token}",
            data=json.dumps(payload),content_type="application/json")

    def test_duplicate_provider_delivery_and_duplicate_milestone_are_idempotent(self):
        first=self._send_webhook("update-1")
        self.assertEqual(first.status_code,200,first.content)
        self.assertFalse(first.json()["duplicate"])
        repeated=self._send_webhook("update-1")
        self.assertEqual(repeated.status_code,200,repeated.content)
        self.assertTrue(repeated.json()["duplicate"])
        second_delivery_same_milestone=self._send_webhook("update-2")
        self.assertEqual(second_delivery_same_milestone.status_code,200,second_delivery_same_milestone.content)
        self.assertFalse(second_delivery_same_milestone.json()["duplicate"])
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM impex_shipment_provider_delivery WHERE subscription_id=%s",
                [self.subscription_id])
            delivery_count=cursor.fetchone()[0]
            cursor.execute(
                "SELECT count(*) FROM impex_shipment_event WHERE shipment_id=%s AND provider='vizion'",
                [self.shipment_id])
            event_count=cursor.fetchone()[0]
            cursor.execute("SELECT current_status FROM impex_shipment WHERE id=%s",[self.shipment_id])
            current_status=cursor.fetchone()[0]
        self.assertEqual(delivery_count,2)
        self.assertEqual(event_count,1)
        self.assertEqual(current_status,"in_transit")


if __name__=="__main__":
    unittest.main()
