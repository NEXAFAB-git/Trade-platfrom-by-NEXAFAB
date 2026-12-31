from __future__ import annotations

import io
import json
import logging
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("DJANGO_SETTINGS_MODULE","impex.settings")
import django
django.setup()

from django.test import Client


class HealthEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client=Client()

    def test_liveness_does_not_depend_on_database(self):
        response=self.client.get("/health/live")
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()["status"],"ok")

    def test_readiness_requires_applied_database_schema(self):
        response=self.client.get("/health/ready")
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()["status"],"ready")
        self.assertRegex(response.json()["schema_version"],r"^\d{4}_[a-z0-9_]+$")

    def test_readiness_fails_closed_when_schema_ledger_is_missing(self):
        with patch("impex.health.connection.cursor") as cursor:
            cursor.return_value.__enter__.return_value.fetchone.return_value=(None,)
            response=self.client.get("/health/ready")
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.json()["reason"],"schema_not_applied")

    def test_safe_request_id_is_returned_and_logged_as_json(self):
        from .logging import JsonLogFormatter
        stream=io.StringIO()
        handler=logging.StreamHandler(stream)
        handler.setFormatter(JsonLogFormatter())
        logger=logging.getLogger("impex.http")
        previous_level=logger.level
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        try:
            response=self.client.get("/health/live",HTTP_X_REQUEST_ID="health-check-123")
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)
            handler.close()
        self.assertEqual(response["X-Request-ID"],"health-check-123")
        record=json.loads(stream.getvalue().strip())
        self.assertEqual(record["request_id"],"health-check-123")
        self.assertEqual(record["route"],"health/live")
        self.assertEqual(record["status_code"],200)

    def test_invalid_request_id_is_replaced(self):
        response=self.client.get("/health/live",HTTP_X_REQUEST_ID="bad request id")
        self.assertNotEqual(response["X-Request-ID"],"bad request id")
        self.assertRegex(response["X-Request-ID"],r"^[0-9a-f]{32}$")
