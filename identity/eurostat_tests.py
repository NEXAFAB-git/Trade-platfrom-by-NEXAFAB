from __future__ import annotations

import unittest
from unittest.mock import patch

from .eurostat import (
    EurostatQueryError,
    fetch_trade_records,
    parse_jsonstat_observations,
)


def jsonstat_fixture():
    return {
        "version": "2.0",
        "class": "dataset",
        "label": "EU trade since 1988 by HS2-4-6 and CN8",
        "source": "ESTAT",
        "updated": "2026-11-13T10:00:00+0100",
        "id": ["freq","reporter","partner","product","flow","indicators","time"],
        "size": [1,1,1,1,1,2,1],
        "dimension": {
            "freq": {"category":{"index":{"M":0},"label":{"M":"Monthly"}}},
            "reporter": {"category":{"index":{"DE":0},"label":{"DE":"Germany"}}},
            "partner": {"category":{"index":{"PK":0},"label":{"PK":"Pakistan"}}},
            "product": {"category":{"index":{"6302":0},"label":{"6302":"Bed linen"}}},
            "flow": {"category":{"index":{"1":0},"label":{"1":"Imports"}}},
            "indicators": {
                "category":{
                    "index":{"VALUE_IN_EUROS":0,"QUANTITY_IN_100KG":1},
                    "label":{"VALUE_IN_EUROS":"Value in euros","QUANTITY_IN_100KG":"Quantity in 100 kg"},
                },
            },
            "time": {"category":{"index":{"2024-01":0},"label":{"2024-01":"January 2024"}}},
        },
        "value": {"0": 12345.5, "1": 10},
        "status": {"1": "c"},
    }


class EurostatAdapterTests(unittest.TestCase):
    def test_parses_jsonstat_cube_into_normalized_trade_observation(self):
        records=parse_jsonstat_observations(jsonstat_fixture())
        self.assertEqual(len(records),1)
        record=records[0]
        self.assertEqual(record["period"],"2024-01")
        self.assertEqual(record["sourceReporterCode"],"DE")
        self.assertEqual(record["sourcePartnerCode"],"PK")
        self.assertEqual(record["flowCode"],"M")
        self.assertEqual(record["cmdCode"],"6302")
        self.assertEqual(record["cmdDesc"],"Bed linen")
        self.assertEqual(record["primaryValue"],"12345.5")
        self.assertEqual(record["tradeValueCurrency"],"EUR")
        self.assertEqual(record["netWgt"],"1000")
        self.assertEqual(record["suppressionStatus"],"partial")
        self.assertEqual(record["valuationBasis"],"Eurostat Comext trade value (EUR)")

    def test_fetch_uses_filtered_comext_dataset_and_monthly_period(self):
        with patch("identity.eurostat._request_json",return_value=jsonstat_fixture()) as request:
            result=fetch_trade_records(
                reporter_code="DE",partner_code="PK",flow_code="M",
                hs_code="6302",periods=["2024-01"])
        url=request.call_args.args[0]
        self.assertIn("DS-045409",url)
        self.assertIn("reporter=DE",url)
        self.assertIn("partner=PK",url)
        self.assertIn("product=6302",url)
        self.assertIn("flow=1",url)
        self.assertIn("time=2024-01",url)
        self.assertEqual(result["metadata"]["provider"],"Eurostat Comext")
        self.assertEqual(result["metadata"]["source_revision"],"2026-11-13T10:00:00+0100")
        self.assertEqual(result["records"][0]["tradeValueCurrency"],"EUR")

    def test_rejects_non_eu_reporter_and_non_iso_partner_before_network(self):
        with patch("identity.eurostat._request_json") as request:
            with self.assertRaisesRegex(EurostatQueryError,"EU-27"):
                fetch_trade_records(
                    reporter_code="GB",partner_code="PK",flow_code="M",
                    hs_code="6302",periods=["2024-01"])
            with self.assertRaisesRegex(EurostatQueryError,"ISO alpha-2"):
                fetch_trade_records(
                    reporter_code="DE",partner_code="PAK",flow_code="M",
                    hs_code="6302",periods=["2024-01"])
        request.assert_not_called()

    def test_rejects_annual_periods_and_unsupported_product_level(self):
        with patch("identity.eurostat._request_json") as request:
            with self.assertRaisesRegex(EurostatQueryError,"YYYY-MM"):
                fetch_trade_records(
                    reporter_code="DE",partner_code="PK",flow_code="M",
                    hs_code="6302",periods=["2024"])
            with self.assertRaisesRegex(EurostatQueryError,"HS2, HS4 or HS6"):
                fetch_trade_records(
                    reporter_code="DE",partner_code="PK",flow_code="M",
                    hs_code="63021000",periods=["2024-01"])
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
