from __future__ import annotations

import unittest
from unittest.mock import patch

from .census import (
    CensusAuthenticationError,
    CensusQueryError,
    CensusRateLimited,
    fetch_country_reference,
    fetch_trade_records,
)


IMPORTS = [
    [
        "CTY_CODE","CTY_NAME","I_COMMODITY","I_COMMODITY_LDESC","COMM_LVL",
        "CON_VAL_MO","CON_CIF_MO","DUT_VAL_MO","CAL_DUT_MO","CON_CHA_MO",
        "CON_QY1_MO","UNIT_QY1","LAST_UPDATE","SUMMARY_LVL","time",
    ],
    [
        "1220","CANADA","6302","Bed linen","HS4","100000","110000",
        "95000","5000","1000","200","KG","2026-04-01","DET","2024-01",
    ],
]


class CensusAdapterTests(unittest.TestCase):
    def test_imports_normalize_historical_duty_cif_and_charges_without_calling_them_tariffs(self):
        with patch.dict("os.environ",{"US_CENSUS_API_KEY":"secret-test-key"}), \
             patch("identity.census._request_json",return_value=IMPORTS) as request:
            result=fetch_trade_records(
                reporter_code=842,partner_code=1220,flow_code="M",
                hs_code="6302",periods=["2024-01"])
        url=request.call_args.args[0]
        self.assertIn("CTY_CODE=1220",url)
        self.assertIn("I_COMMODITY=6302",url)
        self.assertIn("COMM_LVL=HS4",url)
        self.assertIn("secret-test-key",url)
        record=result["records"][0]
        self.assertEqual(record["tradeValueCurrency"],"USD")
        self.assertEqual(record["primaryValue"],"100000")
        self.assertEqual(record["calculatedDuty"],"5000")
        self.assertEqual(record["dutiableValue"],"95000")
        self.assertEqual(record["cifValue"],"110000")
        self.assertEqual(record["chargesAmount"],"1000")
        self.assertAlmostEqual(float(record["effectiveDutyRatio"]),5000/95000)
        self.assertEqual(record["sourcePartnerCode"],"1220")
        self.assertEqual(record["sourcePartnerName"],"CANADA")
        self.assertIsNone(record["netWgt"])
        self.assertIn("not a statutory tariff rate",result["metadata"]["duty_metric_semantics"])
        self.assertIn("not a freight-only quote",result["metadata"]["charges_metric_semantics"])
        self.assertNotIn("secret-test-key",result["metadata"]["source_url"])
        self.assertNotIn("secret-test-key",str(result["metadata"]["request_urls_by_period"]))
        self.assertIn("not endorsed or certified",result["metadata"]["required_notice"].lower())

    def test_exports_use_total_export_value_and_do_not_create_duty_measures(self):
        payload=[
            ["CTY_CODE","CTY_NAME","E_COMMODITY","E_COMMODITY_LDESC","COMM_LVL","ALL_VAL_MO","QTY_1_MO","UNIT_QY1","LAST_UPDATE","SUMMARY_LVL","time"],
            ["1220","CANADA","6302","Bed linen","HS4","250000","400","KG","2026-04-01","DET","2024-01"],
        ]
        with patch.dict("os.environ",{"US_CENSUS_API_KEY":"test-key"}), \
             patch("identity.census._request_json",return_value=payload) as request:
            result=fetch_trade_records(
                reporter_code=842,partner_code=1220,flow_code="X",
                hs_code="6302",periods=["2024-01"])
        record=result["records"][0]
        self.assertEqual(record["primaryValue"],"250000")
        self.assertEqual(record["qty"],"400")
        self.assertIsNone(record["calculatedDuty"])
        self.assertIsNone(record["effectiveDutyRatio"])

    def test_country_reference_uses_source_native_cty_codes_and_redacts_key(self):
        payload=[
            ["CTY_CODE","CTY_NAME","ALL_VAL_MO"],
            ["-","TOTAL FOR ALL COUNTRIES","1000"],
            ["1220","CANADA","100"],
        ]
        with patch.dict("os.environ",{"US_CENSUS_API_KEY":"secret-test-key"}), \
             patch("identity.census._request_json",return_value=payload) as request:
            result=fetch_country_reference()
        self.assertEqual(result["items"],[{
            "code":"1220","source_country_code":"1220","name":"CANADA",
            "iso2":None,"iso3":None,"is_reporter":False,"provider":"us_census_trade"
        }])
        self.assertIn("SUMMARY_LVL=DET",request.call_args.args[0])
        self.assertNotIn("secret-test-key",result["source_url"])

    def test_rejects_non_us_reporter_and_non_census_partner_code_before_network(self):
        with patch("identity.census._request_json") as request:
            with self.assertRaisesRegex(CensusQueryError,"United States"):
                fetch_trade_records(
                    reporter_code=826,partner_code=1220,flow_code="M",
                    hs_code="6302",periods=["2024-01"])
            with self.assertRaisesRegex(CensusQueryError,"four-digit CTY_CODE"):
                fetch_trade_records(
                    reporter_code=842,partner_code=756,flow_code="M",
                    hs_code="6302",periods=["2024-01"])
        request.assert_not_called()

    def test_requires_server_api_key(self):
        with patch.dict("os.environ",{"US_CENSUS_API_KEY":""}):
            with self.assertRaises(CensusAuthenticationError):
                fetch_trade_records(
                    reporter_code=842,partner_code=1220,flow_code="M",
                    hs_code="6302",periods=["2024-01"])

    def test_census_rate_limit_is_typed(self):
        with patch.dict("os.environ",{"US_CENSUS_API_KEY":"test-key"}), \
             patch("identity.census._request_json",side_effect=CensusRateLimited("limited")):
            with self.assertRaises(CensusRateLimited):
                fetch_trade_records(
                    reporter_code=842,partner_code=1220,flow_code="M",
                    hs_code="6302",periods=["2024-01"])


if __name__ == "__main__":
    unittest.main()
