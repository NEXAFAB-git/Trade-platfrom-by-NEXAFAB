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
from .trade_intelligence import _normalize_search


class TradeIntelligenceValidationTests(unittest.TestCase):
    def test_normalizes_supported_annual_search(self):
        result=_normalize_search({
            "reporter_code":"586","partner_code":756,"flow_code":"x",
            "hs_code":"6302","periods":["2024","2023"]})
        self.assertEqual(result,{
            "reporter_code":586,"partner_code":756,"flow_code":"X",
            "hs_code":"6302","periods":["2024","2023"]})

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
        payload={"reporter_code":586,"partner_code":756,"flow_code":"X","hs_code":"6302","periods":["2024"]}
        provider_result={
            "records":[{
                "period":"2024","reporterCode":586,"reporterISO":None,"partnerCode":756,
                "partnerISO":"CHE","flowCode":"X","cmdCode":"6302","cmdDesc":"Bed linen",
                "primaryValue":123456.78,"netWgt":2500,"qty":1000,"qtyUnitAbbr":"kg",
                "legacyEstimationFlag":False,"datasetCode":123456
            }],
            "metadata":{"provider":"UN Comtrade","provider_mode":"public_preview",
                        "periods":["2024"],"record_count":1,"limit_per_period":500,
                        "truncated":False,"elapsed_time":["0.1 secs"],
                        "source_url":"https://comtrade.un.org/data/"}
        }
        with patch("identity.trade_intelligence.fetch_trade_records",return_value=provider_result) as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        provider.assert_called_once()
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

    def test_invalid_search_is_rejected_before_provider_call(self):
        payload={"reporter_code":"PK","partner_code":756,"flow_code":"X","hs_code":"6302","periods":["2024"]}
        with patch("identity.trade_intelligence.fetch_trade_records") as provider:
            response=self.client.post(
                f"/api/businesses/{self.business_id}/trade-intelligence/searches",
                data=json.dumps(payload),content_type="application/json")
        self.assertEqual(response.status_code,400)
        provider.assert_not_called()
