from __future__ import annotations

import json
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from .fx import fetch_fx_rate, FXRateUnavailable, InvalidCurrency


class FrankfurterAdapterTests(unittest.TestCase):
    def test_fetches_and_validates_v2_reference_rate(self):
        payload={"base":"USD","quote":"CHF","rate":Decimal("0.923456789012").__str__(),"date":"2026-12-28"}
        response=BytesIO(json.dumps(payload).encode())
        with patch("identity.fx.urlopen",return_value=response) as urlopen:
            result=fetch_fx_rate("usd","chf")
        self.assertEqual(result["rate"],Decimal("0.923456789012"))
        self.assertEqual(result["effective_date"],date(2026,12,28))
        self.assertEqual(result["source"],"Frankfurter v2 blended reference rate")
        self.assertEqual(urlopen.call_args.kwargs["timeout"],6)

    def test_same_currency_does_not_call_provider(self):
        with patch("identity.fx.urlopen") as urlopen:
            result=fetch_fx_rate("CHF","CHF")
        self.assertEqual(result["rate"],Decimal("1"))
        self.assertEqual(result["source"],"same_currency")
        urlopen.assert_not_called()

    def test_unknown_currency_is_reported_as_invalid_input(self):
        error=HTTPError("https://api.frankfurter.dev/v2/rate/zzz/chf",404,"Not Found",None,None)
        with patch("identity.fx.urlopen",side_effect=error):
            with self.assertRaises(InvalidCurrency):
                fetch_fx_rate("ZZZ","CHF")

    def test_network_failure_is_reported_as_provider_unavailable(self):
        with patch("identity.fx.urlopen",side_effect=URLError("offline")):
            with self.assertRaises(FXRateUnavailable):
                fetch_fx_rate("USD","CHF")

    def test_malformed_provider_payload_is_rejected(self):
        with patch("identity.fx.urlopen",return_value=BytesIO(b'{"base":"USD","quote":"CHF","rate":0}')):
            with self.assertRaises(FXRateUnavailable):
                fetch_fx_rate("USD","CHF")
