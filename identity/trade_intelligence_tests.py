from __future__ import annotations

import json
import os
import unittest
import uuid
from unittest.mock import patch

os.environ.setdefault("DJANGO_SETTINGS_MODULE","impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE","false")
os.environ.setdefault("UN_COMTRADE_DATA_USE_AUTHORIZED","true")
import django
django.setup()

from django.conf import settings
from django.db import connection
from django.test import Client

from .security import hash_secret
from .comtrade import fetch_trade_records
from .trade_intelligence import _normalize_search


class TradeIntelligenceValidationTests(unittest.TestCase):
    def test_normalizes_supported_annual_search(self):
        result=_normalize_search({
            "reporter_code":"586","partner_code":756,"flow_code":"x",
            "hs_code":"6302","periods":["2024","2023"]})
        self.assertEqual(result,{
            "reporter_code":586,"partner_code":756,"flow_code":"X",
            "hs_code":"6302","periods":["2024","2023"]})

    def test_import_export_filters_map_origin_and_destination_to_reporter_partner(self):
        common={"origin_country_code":586,"destination_country_code":756,
                "hs_code":"6302","periods":["2024","2023"]}
        export=_normalize_search({**common,"trade_direction":"export"})
        self.assertEqual((export["reporter_code"],export["partner_code"],export["flow_code"]),(586,756,"X"))
        self.assertEqual((export["origin_country_code"],export["destination_country_code"]),(586,756))
        imported=_normalize_search({**common,"trade_direction":"import"})
        self.assertEqual((imported["reporter_code"],imported["partner_code"],imported["flow_code"]),(756,586,"M"))
        all_destinations=_normalize_search({**common,"destination_country_code":"all","trade_direction":"export"})
        self.assertEqual((all_destinations["reporter_code"],all_destinations["partner_code"]),(586,"all"))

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
        payload={"origin_country_code":586,"destination_country_code":756,"trade_direction":"export","hs_code":"6302","periods":["2024","2023"]}
        provider_result={
            "records":[{
                "period":"2024","reporterCode":586,"reporterISO":None,"partnerCode":756,
                "partnerISO":"CHE","flowCode":"X","cmdCode":"6302","cmdDesc":"Bed linen",
                "primaryValue":123456.78,"netWgt":2500,"qty":1000,"qtyUnitAbbr":"kg",
                "legacyEstimationFlag":False,"datasetCode":123456
            },{
                "period":"2023","reporterCode":586,"reporterISO":None,"partnerCode":756,
                "partnerISO":"CHE","flowCode":"X","cmdCode":"6302","cmdDesc":"Bed linen",
                "primaryValue":100000,"netWgt":2300,"qty":900,"qtyUnitAbbr":"kg",
                "legacyEstimationFlag":False,"datasetCode":123457
            }],
            "metadata":{"provider":"UN Comtrade","provider_mode":"public_preview",
                        "periods":["2024","2023"],"record_count":2,"limit_per_period":500,
                        "truncated":False,"elapsed_time":["0.1 secs"],
                        "source_url":"https://comtrade.un.org/data/"}
        }
        with patch("identity.trade_intelligence.fetch_trade_records",return_value=provider_result) as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        provider.assert_called_once_with(reporter_code=586,partner_code=756,flow_code="X",hs_code="6302",periods=["2024","2023"])
        search=response.json()["search"]
        self.assertEqual(search["result_count"],2)
        self.assertEqual(search["provider_mode"],"public_preview")
        detail=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        record=detail.json()["records"][0]
        self.assertEqual(record["trade_value"],"123456.780000")
        self.assertIsNone(record["reporter_iso"])
        self.assertEqual(record["trade_value_currency"],"USD")
        self.assertEqual(detail.json()["pagination"]["total"],2)
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_trade_country_reference
                   (reporter_code,name,iso2,iso3,is_group,source_url,retrieved_at)
                   VALUES (756,'Switzerland','CH','CHE',false,
                           'https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json',now())
                   ON CONFLICT (reporter_code) DO UPDATE SET name=EXCLUDED.name""")
        analysis=self.client.get(
            f"/api/businesses/{self.business_id}/trade-intelligence/searches/{search['id']}/analysis")
        self.assertEqual(analysis.status_code,200,analysis.content)
        self.assertEqual(analysis.json()["summary"]["total_trade_value_usd"],"223456.780000")
        self.assertEqual(analysis.json()["annual_trend"][0]["period"],"2023")
        self.assertEqual(analysis.json()["annual_trend"][1]["period"],"2024")
        self.assertEqual(analysis.json()["top_partner_markets"][0]["partner_name"],"Switzerland")
        self.assertEqual(analysis.json()["top_partner_markets"][0]["share_pct"],"100.00")
        self.assertEqual(analysis.json()["top_partner_markets"][0]["period_growth_pct"],"23.46")
        self.assertEqual(analysis.json()["market_signal"]["signal"],"growing_trade_flow")
        self.assertEqual(analysis.json()["market_signal"]["latest_growth_pct"],"23.46")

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
        partner_reference={"records":[],"metadata":{"source_url":"https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json"}}
        with patch("identity.trade_intelligence.fetch_reporter_reference",return_value=reference) as fetch, \
             patch("identity.trade_intelligence.fetch_partner_reference",return_value=partner_reference) as partner_fetch:
            first=self.client.get(f"/api/businesses/{self.business_id}/trade-intelligence/reference-countries")
            second=self.client.get(f"/api/businesses/{self.business_id}/trade-intelligence/reference-countries",{"q":"pak"})
        self.assertEqual(first.status_code,200,first.content)
        self.assertEqual(first.json()["pagination"]["total"],2)
        self.assertEqual(first.json()["refreshed"],True)
        self.assertEqual(second.status_code,200,second.content)
        self.assertEqual(second.json()["countries"][0]["code"],586)
        self.assertEqual(second.json()["countries"][0]["iso3"],"PAK")
        fetch.assert_called_once()
        partner_fetch.assert_called_once()

    def test_comtrade_data_access_is_disabled_without_redistribution_authorization(self):
        payload={"reporter_code":586,"partner_code":756,"flow_code":"X","hs_code":"6302","periods":["2024"]}
        with patch.dict(os.environ,{"UN_COMTRADE_DATA_USE_AUTHORIZED":"false"}), \
             patch("identity.trade_intelligence.fetch_trade_records") as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,503)
        provider.assert_not_called()

    def test_invalid_search_is_rejected_before_provider_call(self):
        payload={"reporter_code":"PK","partner_code":756,"flow_code":"X","hs_code":"6302","periods":["2024"]}
        with patch("identity.trade_intelligence.fetch_trade_records") as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,400)
        provider.assert_not_called()


class ComtradeAdapterTests(unittest.TestCase):
    def test_public_preview_fetches_each_year_with_fair_use_delay(self):
        payload={"data":[{"period":"2024","reporterCode":586,"partnerCode":756}],"elapsedTime":"0.1 secs"}
        with patch.dict(os.environ,{"UN_COMTRADE_API_KEY":""}), \
             patch("identity.comtrade._request_json",return_value=payload) as request, \
             patch("identity.comtrade.time.sleep") as sleep:
            result=fetch_trade_records(reporter_code=586,partner_code="all",
                flow_code="X",hs_code="6302",periods=["2024","2023"])
        self.assertEqual(result["metadata"]["provider_mode"],"public_preview")
        self.assertEqual(result["metadata"]["record_count"],2)
        self.assertEqual(request.call_count,2)
        self.assertIn("period=2024",request.call_args_list[0].args[0])
        self.assertIn("partnerCode=all",request.call_args_list[0].args[0])
        self.assertIn("period=2023",request.call_args_list[1].args[0])
        sleep.assert_called_once_with(1.05)

    def test_registered_api_uses_server_key_and_marks_record_cap_partial(self):
        payload={"data":[{} for _ in range(100000)],"elapsedTime":"1 secs"}
        with patch.dict(os.environ,{"UN_COMTRADE_API_KEY":"server-secret"}), \
             patch("identity.comtrade._request_json",return_value=payload) as request:
            result=fetch_trade_records(reporter_code=586,partner_code=0,
                flow_code="M",hs_code="TOTAL",periods=["2024"])
        self.assertEqual(result["metadata"]["provider_mode"],"registered_data_api")
        self.assertTrue(result["metadata"]["truncated"])
        self.assertEqual(request.call_count,1)
        self.assertEqual(request.call_args.args[1],"server-secret")
        self.assertIn("maxRecords=100000",request.call_args.args[0])
