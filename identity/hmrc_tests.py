from __future__ import annotations

import unittest
from unittest.mock import patch

from .hmrc import (
    HmrcQueryError,
    HmrcRateLimited,
    HmrcUnavailable,
    fetch_trade_records,
    _fetch_values,
    _suppression_status,
)


class HmrcAdapterTests(unittest.TestCase):
    def _responses(self, suppression_index=5):
        return [
            {"value":[{
                "CountryId":88,"CountryCodeNumeric":"756",
                "CountryCodeAlpha":"CHE","CountryName":"Switzerland",
            }]},
            {"value":[{
                "CommodityId":6302,"Hs4Code":"6302",
                "Hs4Description":"Bed linen",
            }]},
            {"value":[{
                "MonthId":202401,"FlowTypeId":3,"SuppressionIndex":suppression_index,
                "CommodityId":6302,"CountryId":88,"Value":12345.5,
                "NetMass":None,"SuppUnit":None,
            }]},
        ]

    def test_fetches_aggregate_ots_only_and_normalizes_monthly_gbp_observation(self):
        with patch("identity.hmrc._request_json",side_effect=self._responses()) as request, \
             patch("identity.hmrc.time.sleep") as sleep:
            result=fetch_trade_records(
                reporter_code=826,partner_code=756,flow_code="M",
                hs_code="6302",periods=["2024-01"])
        self.assertEqual(request.call_count,3)
        self.assertEqual(sleep.call_count,2)
        self.assertIn("CountryCodeNumeric",request.call_args_list[0].args[0])
        self.assertIn("Hs4Code",request.call_args_list[1].args[0])
        self.assertIn("FlowTypeId",request.call_args_list[2].args[0])
        self.assertIn("CommodityId",request.call_args_list[2].args[0])
        record=result["records"][0]
        self.assertEqual(record["period"],"2024-01")
        self.assertEqual(record["reporterCode"],826)
        self.assertEqual(record["partnerCode"],756)
        self.assertEqual(record["flowCode"],"M")
        self.assertEqual(record["tradeValueCurrency"],"GBP")
        self.assertEqual(record["suppressionStatus"],"partial")
        self.assertIsNone(record["netWgt"])
        self.assertFalse(result["metadata"]["trader_level_data_used"])
        self.assertIn("country of dispatch",result["metadata"]["partner_country_semantics"])

    def test_rejects_non_uk_reporter_before_network_call(self):
        with patch("identity.hmrc._request_json") as request:
            with self.assertRaisesRegex(HmrcQueryError,"only reports UK trade"):
                fetch_trade_records(
                    reporter_code=840,partner_code=756,flow_code="M",
                    hs_code="6302",periods=["2024-01"])
        request.assert_not_called()

    def test_rejects_total_and_non_monthly_periods(self):
        with patch("identity.hmrc._request_json") as request:
            with self.assertRaisesRegex(HmrcQueryError,"HS2, HS4 or HS6"):
                fetch_trade_records(
                    reporter_code=826,partner_code=756,flow_code="M",
                    hs_code="TOTAL",periods=["2024-01"])
            with self.assertRaisesRegex(HmrcQueryError,"YYYY-MM"):
                fetch_trade_records(
                    reporter_code=826,partner_code=756,flow_code="M",
                    hs_code="6302",periods=["2024"])
        request.assert_not_called()

    def test_unknown_or_ambiguous_partner_mapping_is_rejected(self):
        with patch("identity.hmrc._request_json",return_value={"value":[]}):
            with self.assertRaisesRegex(HmrcQueryError,"no unique country mapping"):
                fetch_trade_records(
                    reporter_code=826,partner_code=999,flow_code="X",
                    hs_code="6302",periods=["2024-01"])

    def test_suppression_index_is_never_interpreted_as_zero_value(self):
        self.assertEqual(_suppression_status(0),"none")
        self.assertEqual(_suppression_status(1),"complete")
        self.assertEqual(_suppression_status(2),"partial")
        self.assertEqual(_suppression_status(5),"partial")
        self.assertEqual(_suppression_status(None),"unknown")

    def test_odata_pagination_rejects_untrusted_next_link(self):
        payload={"value":[],"@odata.nextLink":"https://example.invalid/steal"}
        with patch("identity.hmrc._request_json",return_value=payload):
            with self.assertRaisesRegex(HmrcUnavailable,"unexpected pagination link"):
                _fetch_values("https://api.uktradeinfo.com/OTS")

    def test_odata_rate_limit_is_typed(self):
        with patch("identity.hmrc._request_json",side_effect=HmrcRateLimited("limited")):
            with self.assertRaises(HmrcRateLimited):
                _fetch_values("https://api.uktradeinfo.com/OTS")


if __name__ == "__main__":
    unittest.main()
