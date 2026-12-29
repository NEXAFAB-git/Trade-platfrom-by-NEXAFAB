from __future__ import annotations

import json
import os
import unittest
from io import BytesIO
from urllib.error import HTTPError
from unittest.mock import patch

from .vizion import (
    create_container_reference, VizionAuthenticationError,
    VizionRateLimited, VizionQueryError,
)


class VizionAdapterTests(unittest.TestCase):
    def test_missing_api_key_is_not_treated_as_live_tracking(self):
        with patch.dict(os.environ,{"VIZION_API_KEY":""}):
            with self.assertRaises(VizionAuthenticationError):
                create_container_reference(
                    container_id="MSCU1234567",carrier_code="MSCU",
                    callback_url="https://app.example.test/api/webhooks/vizion/token")

    def test_create_reference_sends_key_and_callback_and_redacts_callback_from_metadata(self):
        response=BytesIO(json.dumps({
            "message":"Reference created successfully.",
            "reference":{
                "id":"ref-123","organization_id":"org-123","container_id":"MSCU1234567",
                "carrier_scac":"MSCU","callback_url":"https://app.example.test/private-token",
                "active":True
            }
        }).encode())
        with patch.dict(os.environ,{"VIZION_API_KEY":"test-server-key"}), \
             patch("identity.vizion.urlopen",return_value=response) as urlopen:
            result=create_container_reference(
                container_id="MSCU1234567",carrier_code="MSCU",
                callback_url="https://app.example.test/api/webhooks/vizion/private-token")
        request=urlopen.call_args.args[0]
        self.assertEqual(request.get_method(),"POST")
        self.assertEqual(request.get_header("X-api-key"),"test-server-key")
        body=json.loads(request.data.decode())
        self.assertEqual(body["container_id"],"MSCU1234567")
        self.assertIn("private-token",body["callback_url"])
        self.assertEqual(result["reference_id"],"ref-123")
        self.assertNotIn("callback_url",result["metadata"])

    def test_provider_errors_are_classified(self):
        rate=HTTPError("https://prod.vizionapi.com/references",429,"Too Many Requests",None,None)
        invalid=HTTPError("https://prod.vizionapi.com/references",400,"Bad Request",None,None)
        with patch.dict(os.environ,{"VIZION_API_KEY":"key"}), \
             patch("identity.vizion.urlopen",side_effect=rate):
            with self.assertRaises(VizionRateLimited):
                create_container_reference(container_id="MSCU1234567",carrier_code="MSCU",callback_url="https://app.test/hook")
        with patch.dict(os.environ,{"VIZION_API_KEY":"key"}), \
             patch("identity.vizion.urlopen",side_effect=invalid):
            with self.assertRaises(VizionQueryError):
                create_container_reference(container_id="MSCU1234567",carrier_code="MSCU",callback_url="https://app.test/hook")
