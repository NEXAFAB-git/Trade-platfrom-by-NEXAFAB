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
