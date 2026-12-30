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

from django.conf import settings
from django.db import connection
from django.test import Client

from .security import hash_secret
from .comtrade import fetch_trade_records, ComtradeUnavailable
from .trade_intelligence import _normalize_search


class TradeIntelligenceValidationTests(unittest.TestCase):
    def test_normalizes_supported_annual_search(self):
        result=_normalize_search({
            "reporter_code":"586","partner_code":756,"flow_code":"x",
            "hs_code":"6302","periods":["2024","2023"]})
        self.assertEqual(result,{
            "reporter_code":586,"partner_code":756,"flow_code":"X",
            "hs_code":"6302","periods":["2024","2023"],"period_frequency":"annual","unsupported_filters":{}})

    def test_normalizes_monthly_periods_without_mixing_frequencies(self):
        result=_normalize_search({
            "reporter_code":586,"partner_code":756,"flow_code":"X",
            "hs_code":"6302","periods":["2024-01","2024-02"]})
        self.assertEqual(result["period_frequency"],"monthly")
        self.assertEqual(result["periods"],["2024-01","2024-02"])

    def test_normalizes_iso_alpha2_country_codes(self):
        result=_normalize_search({
            "origin_country_code":"pk","destination_country_code":"de",
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"]})
        self.assertEqual(result["reporter_code"],"DE")
        self.assertEqual(result["partner_code"],"PK")
        self.assertEqual(result["flow_code"],"M")
        self.assertEqual(result["origin_country_code"],"PK")

    def test_preserves_operational_filters_as_explicitly_unsupported(self):
        result=_normalize_search({
            "origin_country_code":756,"destination_country_code":826,
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"],
            "container_id":"ABCD1234567","vessel_name":"EXAMPLE VESSEL",
            "shipment_status":"in_transit",
        })
        self.assertEqual(result["unsupported_filters"],{
            "container_id":"ABCD1234567",
            "vessel_name":"EXAMPLE VESSEL",
            "shipment_status":"in_transit",
        })

    def test_rejects_mixed_numeric_and_iso_country_code_systems(self):
        with self.assertRaisesRegex(ValueError,"Use matching country-code systems"):
            _normalize_search({
                "origin_country_code":586,"destination_country_code":"DE",
                "trade_direction":"import","hs_code":"6302","periods":["2024-01"]})

    def test_rejects_mixed_annual_and_monthly_periods(self):
        with self.assertRaisesRegex(ValueError,"Do not mix annual and monthly"):
            _normalize_search({
                "reporter_code":586,"partner_code":756,"flow_code":"X",
                "hs_code":"6302","periods":["2024","2024-01"]})

    def test_import_export_filters_map_origin_and_destination_to_reporter_partner(self):
        common={"origin_country_code":586,"destination_country_code":756,
                "hs_code":"6302","periods":["2024"]}
        export=_normalize_search({**common,"trade_direction":"export"})
        self.assertEqual((export["reporter_code"],export["partner_code"],export["flow_code"]),(586,756,"X"))
        self.assertEqual((export["origin_country_code"],export["destination_country_code"]),(586,756))
        imported=_normalize_search({**common,"trade_direction":"import"})
        self.assertEqual((imported["reporter_code"],imported["partner_code"],imported["flow_code"]),(756,586,"M"))

    def test_rejects_invalid_country_flow_hs_and_periods(self):
        base={"reporter_code":586,"partner_code":756,"flow_code":"X","hs_code":"6302","periods":["2024"]}
        for key,value in (
            ("reporter_code","PK"),("flow_code","IMPORT"),("hs_code","6302.10"),
            ("periods",[]),("periods",["2027"]),("periods",["20A4"]),
            ("periods",["2024","2024"]),("periods",["2024"]*6)):
            data=dict(base);data[key]=value
            with self.subTest(key=key,value=value):
                with self.assertRaises(ValueError):
                    _normalize_search(data)


class TradeIntelligenceApiTests(unittest.TestCase):
    def setUp(self):
        self._rate_limit_patcher=patch("identity.trade_intelligence.enforce_rate_limit")
        self._rate_limit_patcher.start()
        self.addCleanup(self._rate_limit_patcher.stop)
        self.user_id=str(uuid.uuid4())
        self.business_id=str(uuid.uuid4())
        self.session="trade-intel-"+uuid.uuid4().hex
        self.client=Client()
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now())""",
                [self.user_id,f"trade-intel-{uuid.uuid4().hex}@example.test"])
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day','127.0.0.1')""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session)])
            c.execute(
                """INSERT INTO impex_buyer_business (id,name,country_code,status,created_by_actor_id)
                   VALUES (%s,'Trade Intelligence Buyer','PK','active',%s)""",
                [self.business_id,self.user_id])
            c.execute(
                """INSERT INTO impex_buyer_membership (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.business_id,self.user_id])
        self.client.cookies[settings.SESSION_COOKIE_NAME]=self.session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_trade_intelligence_search WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id=%s",[self.user_id])
            c.execute("DELETE FROM impex_user WHERE id=%s",[self.user_id])

    def test_search_persists_source_records_and_detail_is_business_scoped(self):
        payload={"origin_country_code":586,"destination_country_code":756,"trade_direction":"export","hs_code":"6302","periods":["2024"]}
        provider_result={
            "records":[{
                "period":"2024","reporterCode":586,"reporterISO":None,"partnerCode":756,
                "partnerISO":"CHE","flowCode":"X","cmdCode":"6302","cmdDesc":"Bed linen",
                "primaryValue":123456.78,"tradeValueCurrency":"USD","netWgt":2500,"qty":1000,"qtyUnitAbbr":"kg",
                "legacyEstimationFlag":False,"datasetCode":123456
            }],
            "metadata":{"provider":"UN Comtrade","provider_mode":"public_preview",
                        "periods":["2024"],"record_count":1,"limit_per_period":500,
                        "truncated":False,"elapsed_time":["0.1 secs"],
                        "source_url":"https://comtrade.un.org/data/"}
        }
        with patch.dict(os.environ,{
            "UN_COMTRADE_API_KEY":"test-key",
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED":"true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE":"test-approval-record",
        }), patch("identity.trade_intelligence.fetch_trade_records",return_value=provider_result) as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        provider.assert_called_once_with(reporter_code=586,partner_code=756,flow_code="X",hs_code="6302",periods=["2024"])
        search=response.json()["search"]
        self.assertEqual(search["result_count"],1)
        self.assertEqual(search["provider_mode"],"public_preview")
        detail=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        record=detail.json()["records"][0]
        self.assertEqual(record["trade_value"],"123456.780000")
        self.assertIsNone(record["reporter_iso"])
        self.assertEqual(record["trade_value_currency"],"USD")
        self.assertEqual(detail.json()["pagination"]["total"],1)

    def test_country_reference_refreshes_and_then_uses_cached_official_codes(self):
        reference={
            "records":[
                {"reporterCode":586,"reporterDesc":"Pakistan","reporterCodeIsoAlpha2":"PK",
                 "reporterCodeIsoAlpha3":"PAK","isGroup":False,"entryEffectiveDate":"1947-08-14T00:00:00"},
                {"reporterCode":756,"reporterDesc":"Switzerland","reporterCodeIsoAlpha2":"CH",
                 "reporterCodeIsoAlpha3":"CHE","isGroup":False,"entryEffectiveDate":"1900-01-01T00:00:00"},
                {"reporterCode":0,"reporterDesc":"World","reporterCodeIsoAlpha2":"W0",
                 "reporterCodeIsoAlpha3":"WLD","isGroup":True,"entryEffectiveDate":"1900-01-01T00:00:00"}
            ],
            "metadata":{"source_url":"https://comtradeapi.un.org/files/v1/app/reference/Reporters.json"}
        }
        with patch.dict(os.environ,{
            "UN_COMTRADE_API_KEY":"test-key",
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED":"true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE":"test-approval-record",
        }), patch("identity.trade_intelligence.fetch_reporter_reference",return_value=reference) as fetch:
            first=self.client.get(f"/api/businesses/{self.business_id}/trade-intelligence/reference-countries")
            second=self.client.get(f"/api/businesses/{self.business_id}/trade-intelligence/reference-countries",{"q":"pak"})
        self.assertEqual(first.status_code,200,first.content)
        self.assertEqual(first.json()["pagination"]["total"],2)
        self.assertEqual(first.json()["refreshed"],True)
        self.assertEqual(second.status_code,200,second.content)
        self.assertEqual(second.json()["countries"][0]["code"],586)
        self.assertEqual(second.json()["countries"][0]["iso3"],"PAK")
        fetch.assert_called_once()

    
    def test_uk_monthly_search_routes_to_hmrc_and_persists_currency_and_suppression(self):
        payload={
            "origin_country_code":756,"destination_country_code":826,
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"],
        }
        provider_result={
            "records":[{
                "period":"2024-01","reporterCode":826,"reporterISO":"GBR",
                "partnerCode":756,"partnerISO":"CHE","sourceReporterCode":"GB",
                "sourcePartnerCode":"88","flowCode":"M","cmdCode":"6302",
                "cmdDesc":"Bed linen","primaryValue":12345.5,"tradeValueCurrency":"GBP",
                "netWgt":None,"qty":None,"qtyUnitAbbr":None,
                "suppressionStatus":"partial","valuationBasis":"HMRC OTS Value (GBP)",
            }],
            "metadata":{
                "provider":"HMRC UK Trade Info","provider_mode":"OTS_monthly","dataset":"OTS",
                "periods":["2024-01"],"record_count":1,"truncated":False,
                "request_urls_by_period":{"2024-01":"https://api.uktradeinfo.com/OTS?sample=1"},
                "source_url":"https://api.uktradeinfo.com/OTS?sample=1",
            },
        }
        with patch.dict(os.environ,{
            "IMPEX_PROVIDER_HMRC_ENABLED":"true",
            "IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE":"test-ogl-review",
        }), patch("identity.trade_intelligence.fetch_hmrc_trade_records",return_value=provider_result) as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        provider.assert_called_once_with(
            reporter_code=826,partner_code=756,flow_code="M",
            hs_code="6302",periods=["2024-01"])
        search=response.json()["search"]
        self.assertEqual(search["provider"],"HMRC UK Trade Info")
        detail=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        record=detail.json()["records"][0]
        self.assertEqual(record["period_frequency"],"monthly")
        self.assertEqual(record["trade_value_currency"],"GBP")
        self.assertEqual(record["suppression_status"],"partial")
        self.assertEqual(record["source_reporter_code"],"GB")
        self.assertEqual(record["source_partner_code"],"88")

    def test_hmrc_is_not_selected_for_non_uk_reporter(self):
        payload={
            "origin_country_code":586,"destination_country_code":756,
            "trade_direction":"export","hs_code":"6302","periods":["2024-01"],
            "provider":"hmrc_uk_trade_info",
        }
        with patch.dict(os.environ,{
            "IMPEX_PROVIDER_HMRC_ENABLED":"true",
            "IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE":"test-ogl-review",
        }), patch("identity.trade_intelligence.fetch_hmrc_trade_records") as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,503,response.content)
        provider.assert_not_called()

    def test_eurostat_monthly_search_routes_and_persists_eur_and_weight(self):
        payload={
            "origin_country_code":"PK","destination_country_code":"DE",
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"],
            "provider":"eurostat_comext",
        }
        provider_result={
            "records":[{
                "period":"2024-01","reporterCode":None,"reporterISO":None,
                "partnerCode":None,"partnerISO":None,"sourceReporterCode":"DE",
                "sourcePartnerCode":"PK","flowCode":"M","cmdCode":"6302",
                "cmdDesc":"Bed linen","classificationSystem":"HS",
                "primaryValue":"12345.5","tradeValueCurrency":"EUR",
                "netWgt":"1000","qty":None,"qtyUnitAbbr":None,
                "suppressionStatus":"none","estimationFlag":False,
                "valuationBasis":"Eurostat Comext trade value (EUR)",
            }],
            "metadata":{
                "provider":"Eurostat Comext","provider_mode":"DS-045409_monthly",
                "dataset":"DS-045409","source_revision":"2026-11-13",
                "periods":["2024-01"],"record_count":1,"truncated":False,
                "request_urls_by_period":{"2024-01":"https://ec.europa.eu/eurostat/api/comext/sample"},
                "source_url":"https://ec.europa.eu/eurostat/api/comext/sample",
            },
        }
        with patch.dict(os.environ,{
            "IMPEX_PROVIDER_EUROSTAT_ENABLED":"true",
            "IMPEX_PROVIDER_EUROSTAT_DATA_USE_EVIDENCE":"test-eu-dataset-review",
        }), patch("identity.trade_intelligence.fetch_eurostat_trade_records",return_value=provider_result) as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        provider.assert_called_once_with(
            reporter_code="DE",partner_code="PK",flow_code="M",
            hs_code="6302",periods=["2024-01"])
        search=response.json()["search"]
        self.assertEqual(search["provider"],"Eurostat Comext")
        detail=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        record=detail.json()["records"][0]
        self.assertEqual(record["period_frequency"],"monthly")
        self.assertEqual(record["trade_value_currency"],"EUR")
        self.assertEqual(float(record["net_weight_kg"]),1000.0)
        self.assertEqual(record["source_reporter_code"],"DE")
        self.assertEqual(record["source_partner_code"],"PK")

    def test_census_country_reference_returns_source_native_cty_codes(self):
        reference={
            "items":[{
                "code":"1220","source_country_code":"1220","name":"CANADA",
                "iso2":None,"iso3":None,"is_reporter":False,"provider":"us_census_trade",
            }],
            "source_url":"https://api.census.gov/data/timeseries/intltrade/exports/hs?time=2024-01&key=[REDACTED]",
        }
        with patch.dict(os.environ,{
            "US_CENSUS_API_KEY":"test-secret",
            "IMPEX_PROVIDER_US_CENSUS_ENABLED":"true",
            "IMPEX_PROVIDER_US_CENSUS_DATA_USE_EVIDENCE":"test-census-terms-review",
        }), patch("identity.trade_intelligence.fetch_census_country_reference",return_value=reference), \
             patch("identity.trade_intelligence.enforce_rate_limit"):
            response=self.client.get(
                f"/api/businesses/{self.business_id}/trade-intelligence/reference-countries?provider=us_census_trade")
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()["countries"][0]["code"],"1220")
        self.assertEqual(response.json()["provider"],"us_census_trade")

    def test_selection_mode_requires_provider_only_for_explicit_mode(self):
        base={
            "origin_country_code":756,"destination_country_code":826,
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"],
        }
        with patch("identity.trade_intelligence.select_trade_statistics_provider"):
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps({**base,"selection_mode":"explicit"}),
                content_type="application/json")
        self.assertEqual(response.status_code,400)
        with patch("identity.trade_intelligence.select_trade_statistics_provider"):
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps({**base,"selection_mode":"automatic","provider":"hmrc_uk_trade_info"}),
                content_type="application/json")
        self.assertEqual(response.status_code,400)

    def test_all_eligible_mode_fans_out_and_reports_unsupported_shipment_filters(self):
        payload={
            "origin_country_code":756,"destination_country_code":826,
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"],
            "selection_mode":"all_eligible","container_id":"ABCD1234567",
            "vessel_imo":"1234567","shipment_status":"in_transit",
        }
        hmrc_result={
            "records":[{
                "period":"2024-01","reporterCode":826,"reporterISO":"GBR",
                "partnerCode":756,"partnerISO":"PAK","sourceReporterCode":"826",
                "sourcePartnerCode":"756","flowCode":"M","cmdCode":"6302",
                "classificationSystem":"HS","primaryValue":"100","tradeValueCurrency":"GBP",
                "netWgt":"10","qty":None,"qtyUnitAbbr":None,
                "suppressionStatus":"none","estimationFlag":False,
                "valuationBasis":"HMRC monthly trade value",
            }],
            "metadata":{
                "provider":"HMRC UK Trade Info","provider_mode":"OTS_monthly",
                "source_url":"https://api.uktradeinfo.com/OTS?$filter=sample",
                "request_urls_by_period":{"2024-01":"https://api.uktradeinfo.com/OTS?$filter=sample"},
                "truncated":False,
            },
        }
        eurostat_result={
            "records":[{
                "period":"2024-01","reporterCode":None,"reporterISO":None,
                "partnerCode":None,"partnerISO":None,"sourceReporterCode":"DE",
                "sourcePartnerCode":"PK","flowCode":"M","cmdCode":"6302",
                "classificationSystem":"HS","primaryValue":"200","tradeValueCurrency":"EUR",
                "netWgt":"20","qty":None,"qtyUnitAbbr":None,
                "suppressionStatus":"none","estimationFlag":False,
                "valuationBasis":"Eurostat Comext trade value (EUR)",
            }],
            "metadata":{
                "provider":"Eurostat Comext","provider_mode":"DS-045409_monthly",
                "source_url":"https://ec.europa.eu/eurostat/api/comext/sample",
                "request_urls_by_period":{"2024-01":"https://ec.europa.eu/eurostat/api/comext/sample"},
                "truncated":False,
            },
        }
        providers=[
            {"code":"hmrc_uk_trade_info","name":"HMRC UK Trade Info","capabilities":["hs_code","trade_direction","reporter_country","partner_country","date_range"]},
            {"code":"eurostat_comext","name":"Eurostat Comext","capabilities":["hs_code","trade_direction","reporter_country","partner_country","date_range"]},
        ]
        with patch("identity.trade_intelligence.select_trade_statistics_providers",return_value=providers), \
             patch("identity.trade_intelligence.fetch_hmrc_trade_records",return_value=hmrc_result) as hmrc, \
             patch("identity.trade_intelligence.fetch_eurostat_trade_records",return_value=eurostat_result) as eurostat:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        hmrc.assert_called_once()
        eurostat.assert_called_once()
        search=response.json()["search"]
        self.assertEqual(search["provider"],"Multiple providers")
        self.assertEqual(search["provider_mode"],"all_eligible")
        self.assertEqual(search["result_count"],2)
        self.assertEqual(search["source_metadata"]["sources_queried"],[
            "hmrc_uk_trade_info","eurostat_comext"])
        coverage=search["source_metadata"]["filter_coverage_by_provider"]["hmrc_uk_trade_info"]
        self.assertIn("hs_code",coverage["applied_filters"])
        self.assertTrue(coverage["not_applied_filters"]["container_id"]["requested"])
        self.assertFalse(coverage["not_applied_filters"]["container_id"]["applied"])
        detail=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        self.assertEqual(
            {record["provider"] for record in detail.json()["records"]},
            {"HMRC UK Trade Info","Eurostat Comext"},
        )

    def test_census_monthly_search_persists_duty_cif_and_charges_benchmarks(self):
        payload={
            "origin_country_code":1220,"destination_country_code":842,
            "trade_direction":"import","hs_code":"6302","periods":["2024-01"],
            "provider":"us_census_trade",
        }
        provider_result={
            "records":[{
                "period":"2024-01","reporterCode":842,"reporterISO":"USA",
                "partnerCode":None,"partnerISO":None,"sourceReporterCode":"US",
                "sourcePartnerCode":"1220","sourcePartnerName":"CANADA",
                "flowCode":"M","cmdCode":"6302","cmdDesc":"Bed linen",
                "classificationSystem":"HS","primaryValue":"100000",
                "tradeValueCurrency":"USD","netWgt":None,"qty":"200",
                "qtyUnitAbbr":"KG","calculatedDuty":"5000","dutiableValue":"95000",
                "cifValue":"110000","chargesAmount":"1000",
                "effectiveDutyRatio":"0.0526315789","dutyCurrency":"USD",
                "cifCurrency":"USD","chargesCurrency":"USD",
                "dutyMeasureBasis":"Historical aggregate effective duty ratio; not a statutory tariff rate.",
                "chargesMeasureBasis":"Imports-for-consumption charges; not a freight-only quote.",
                "suppressionStatus":"unknown","estimationFlag":False,
                "valuationBasis":"U.S. imports for consumption total value (USD)",
            }],
            "metadata":{
                "provider":"U.S. Census International Trade API",
                "provider_mode":"imports_hs_monthly","dataset":"timeseries/intltrade/imports/hs",
                "source_revision":"2026-04-01","periods":["2024-01"],"record_count":1,
                "truncated":False,
                "request_urls_by_period":{"2024-01":"https://api.census.gov/data/timeseries/intltrade/imports/hs?time=2024-01&key=[REDACTED]"},
                "source_url":"https://api.census.gov/data/timeseries/intltrade/imports/hs?time=2024-01&key=[REDACTED]",
                "required_notice":"This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.",
            },
        }
        with patch.dict(os.environ,{
            "US_CENSUS_API_KEY":"test-secret",
            "IMPEX_PROVIDER_US_CENSUS_ENABLED":"true",
            "IMPEX_PROVIDER_US_CENSUS_DATA_USE_EVIDENCE":"test-census-terms-review",
        }), patch("identity.trade_intelligence.fetch_census_trade_records",return_value=provider_result) as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        provider.assert_called_once_with(
            reporter_code=842,partner_code="1220",flow_code="M",
            hs_code="6302",periods=["2024-01"])
        search=response.json()["search"]
        self.assertEqual(search["provider"],"U.S. Census International Trade API")
        detail=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        record=detail.json()["records"][0]
        self.assertEqual(record["period_frequency"],"monthly")
        self.assertEqual(record["trade_value_currency"],"USD")
        self.assertEqual(record["source_partner_code"],"1220")
        self.assertEqual(record["source_partner_name"],"CANADA")
        self.assertEqual(record["calculated_duty_amount"],"5000.000000")
        self.assertEqual(record["dutiable_value"],"95000.000000")
        self.assertEqual(record["cif_value"],"110000.000000")
        self.assertEqual(record["charges_amount"],"1000.000000")
        self.assertAlmostEqual(float(record["effective_duty_ratio"]),5000/95000)
        self.assertIn("not a statutory tariff rate",record["duty_measure_basis"])

    def test_search_is_blocked_without_recorded_commercial_permission(self):
        payload={"origin_country_code":586,"destination_country_code":756,"trade_direction":"export","hs_code":"6302","periods":["2024"]}
        with patch.dict(os.environ,{
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED":"",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE":"",
        }), patch("identity.trade_intelligence.fetch_trade_records") as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,503,response.content)
        provider.assert_not_called()

    def test_provider_catalog_is_business_scoped_and_reports_capability_state(self):
        with patch.dict(os.environ,{},clear=True):
            response=self.client.get(f"/api/businesses/{self.business_id}/trade-intelligence/sources")
        self.assertEqual(response.status_code,200,response.content)
        items=response.json()["providers"]
        comtrade=next(item for item in items if item["code"]=="un_comtrade")
        hmrc=next(item for item in items if item["code"]=="hmrc_uk_trade_info")
        self.assertEqual(comtrade["state"],"permission_or_source_review_required")
        self.assertFalse(comtrade["eligible"])
        self.assertEqual(hmrc["state"],"permission_or_source_review_required")
        self.assertEqual(hmrc["readiness"],"implemented")
        self.assertIn("monthly",hmrc["capabilities"])
        self.assertIn("all_eligible",response.json()["selection"]["supported"])

    def test_invalid_search_is_rejected_before_provider_call(self):
        payload={"reporter_code":"PK","partner_code":756,"flow_code":"X","hs_code":"6302","periods":["2024"]}
        with patch("identity.trade_intelligence.fetch_trade_records") as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,400)
        provider.assert_not_called()


class ComtradeAdapterTests(unittest.TestCase):
    def test_fetch_fails_closed_without_written_permission_reference(self):
        with patch.dict(os.environ,{
            "UN_COMTRADE_API_KEY":"test-key",
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED":"true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE":"",
        },clear=False), patch("identity.comtrade._request_json") as request:
            with self.assertRaises(ComtradeUnavailable) as raised:
                fetch_trade_records(reporter_code=586,partner_code=756,
                    flow_code="X",hs_code="6302",periods=["2024"])
        self.assertIn("written redistribution permission",str(raised.exception))
        request.assert_not_called()

    def test_public_preview_fetches_each_year_with_fair_use_delay(self):
        payload={"data":[{"period":"2024","reporterCode":586,"partnerCode":756}],"elapsedTime":"0.1 secs"}
        with patch.dict(os.environ,{
            "UN_COMTRADE_API_KEY":"",
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED":"true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE":"test-approval-record",
        }), patch("identity.comtrade._request_json",return_value=payload) as request, \
             patch("identity.comtrade.time.sleep") as sleep:
            result=fetch_trade_records(reporter_code=586,partner_code=756,
                flow_code="X",hs_code="6302",periods=["2024","2023"])
        self.assertEqual(result["metadata"]["provider_mode"],"public_preview")
        self.assertEqual(result["metadata"]["record_count"],2)
        self.assertEqual(request.call_count,2)
        self.assertIn("period=2024",request.call_args_list[0].args[0])
        self.assertIn("period=2023",request.call_args_list[1].args[0])
        sleep.assert_called_once_with(1.05)

    def test_registered_api_uses_server_key_and_marks_record_cap_partial(self):
        payload={"data":[{} for _ in range(100000)],"elapsedTime":"1 secs"}
        with patch.dict(os.environ,{
            "UN_COMTRADE_API_KEY":"server-secret",
            "IMPEX_PROVIDER_UN_COMTRADE_ENABLED":"true",
            "IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE":"test-approval-record",
        }), patch("identity.comtrade._request_json",return_value=payload) as request:
            result=fetch_trade_records(reporter_code=586,partner_code=0,
                flow_code="M",hs_code="TOTAL",periods=["2024"])
        self.assertEqual(result["metadata"]["provider_mode"],"registered_data_api")
        self.assertTrue(result["metadata"]["truncated"])
        self.assertEqual(request.call_count,1)
        self.assertEqual(request.call_args.args[1],"server-secret")
        self.assertIn("maxRecords=100000",request.call_args.args[0])
