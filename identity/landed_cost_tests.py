from __future__ import annotations

import json
import os
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch

os.environ.setdefault("DJANGO_SETTINGS_MODULE","impex.settings")
os.environ.setdefault("IMPEX_COOKIE_SECURE","false")
import django
django.setup()

from django.conf import settings
from django.db import connection, transaction
from django.test import Client

from .security import hash_secret
from .fx import InvalidCurrency


class LandedCostTests(unittest.TestCase):
    def setUp(self):
        self.user_id=str(uuid.uuid4())
        self.outsider_id=str(uuid.uuid4())
        self.business_id=str(uuid.uuid4())
        self.product_id=str(uuid.uuid4())
        self.session="landed-cost-"+uuid.uuid4().hex
        self.outsider_session="landed-cost-outsider-"+uuid.uuid4().hex
        self.client=Client()
        self.outsider=Client()
        self.ip="10.92.18.44"
        with connection.cursor() as c:
            c.execute(
                """INSERT INTO impex_user (id,email,status,email_verified_at)
                   VALUES (%s,%s,'active',now()),(%s,%s,'active',now())""",
                [self.user_id,f"landed-{uuid.uuid4().hex}@example.test",
                 self.outsider_id,f"landed-outsider-{uuid.uuid4().hex}@example.test"])
            c.execute(
                """INSERT INTO impex_auth_session (id,user_id,token_hash,expires_at,ip_address)
                   VALUES (%s,%s,%s,now()+interval '1 day',%s),
                          (%s,%s,%s,now()+interval '1 day',%s)""",
                [str(uuid.uuid4()),self.user_id,hash_secret(self.session),self.ip,
                 str(uuid.uuid4()),self.outsider_id,hash_secret(self.outsider_session),self.ip])
            c.execute(
                """INSERT INTO impex_buyer_business (id,name,country_code,status,created_by_actor_id)
                   VALUES (%s,'Landed Cost Test Business','PK','active',%s)""",
                [self.business_id,self.user_id])
            c.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [str(uuid.uuid4()),self.business_id,self.user_id])
            c.execute("INSERT INTO impex_product (id,name,is_active) VALUES (%s,'Cotton towel',true)",[self.product_id])
        self.client.cookies[settings.SESSION_COOKIE_NAME]=self.session
        self.outsider.cookies[settings.SESSION_COOKIE_NAME]=self.outsider_session

    def tearDown(self):
        with connection.cursor() as c:
            c.execute("DELETE FROM impex_audit_event WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_landed_cost_scenario WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_product WHERE id=%s",[self.product_id])
            c.execute("DELETE FROM impex_buyer_membership WHERE business_id=%s",[self.business_id])
            c.execute("DELETE FROM impex_buyer_business WHERE id=%s",[self.business_id])
            c.execute("DELETE FROM impex_auth_session WHERE user_id=ANY(%s)",[[self.user_id,self.outsider_id]])
            c.execute("DELETE FROM impex_user WHERE id=ANY(%s)",[[self.user_id,self.outsider_id]])

    def post_json(self,path,payload):
        return self.client.post(path,data=json.dumps(payload),content_type="application/json",REMOTE_ADDR=self.ip)

    def rate(self,base,quote):
        values={("USD","CHF"):Decimal("0.9"),("EUR","CHF"):Decimal("0.95"),("CHF","CHF"):Decimal("1")}
        return {"base":base,"quote":quote,"rate":values[(base,quote)],
                "effective_date":date(2026,12,28),"source":"test reference rate",
                "retrieved_at":datetime.now(timezone.utc)}

    def test_complete_estimate_converts_components_and_persists_provenance(self):
        payload={
            "name":"500 GSM towel import","product_id":self.product_id,
            "origin_country":"PK","destination_country":"CH","quantity":"5000","unit":"piece",
            "base_currency":"CHF","incoterm":"FOB","duty_rate_pct":"5","duty_rate_source":"user tariff assumption",
            "tax_rate_pct":"8","tax_rate_source":"user tax assumption",
            "components":{
                "goods_value":{"amount":"1000","currency":"USD"},
                "freight":{"amount":"100","currency":"USD"},
                "insurance":{"amount":"10","currency":"USD"},
                "handling":{"amount":"50","currency":"CHF"},
                "other_charges":{"amount":"20","currency":"EUR"},
            },
        }
        with patch("identity.landed_cost.fetch_fx_rate",side_effect=self.rate) as fx:
            response=self.post_json(f"/api/businesses/{self.business_id}/landed-cost-scenarios",payload)
        self.assertEqual(response.status_code,201,response.content)
        scenario=response.json()["scenario"]
        self.assertEqual(scenario["completeness_status"],"complete")
        self.assertEqual(scenario["result"]["customs_value"],"999.000000")
        self.assertEqual(scenario["result"]["import_duty"],"49.950000")
        self.assertEqual(scenario["result"]["import_tax"],"83.916000")
        self.assertEqual(scenario["result"]["estimated_total"],"1201.866000")
        self.assertEqual(len(scenario["components"]),8)
        self.assertEqual(scenario["components"][0]["base_currency"],"CHF")
        self.assertEqual(fx.call_count,3)
        detail=self.client.get(f"/api/businesses/{self.business_id}/landed-cost-scenarios/{scenario['id']}")
        self.assertEqual(detail.status_code,200,detail.content)
        self.assertEqual(detail.json()["scenario"]["result"]["estimated_total"],"1201.866000")

    def test_missing_freight_insurance_and_rates_produce_partial_not_false_total(self):
        payload={
            "name":"Incomplete estimate","product_id":self.product_id,
            "origin_country":"PK","destination_country":"CH","quantity":"100","unit":"piece",
            "base_currency":"CHF","components":{"goods_value":{"amount":"100","currency":"CHF"}},
        }
        with patch("identity.landed_cost.fetch_fx_rate",side_effect=self.rate):
            response=self.post_json(f"/api/businesses/{self.business_id}/landed-cost-scenarios",payload)
        self.assertEqual(response.status_code,201,response.content)
        result=response.json()["scenario"]["result"]
        self.assertEqual(result["completeness_status"],"partial")
        self.assertIsNone(result["estimated_total"])
        self.assertIn("freight",result["missing_inputs"])
        self.assertIn("insurance",result["missing_inputs"])
        self.assertIn("duty_rate_pct",result["missing_inputs"])
        self.assertIn("tax_rate_pct",result["missing_inputs"])

    def test_authenticated_non_member_cannot_read_another_business_scenario(self):
        payload={
            "name":"Private estimate","product_id":self.product_id,
            "origin_country":"PK","destination_country":"CH","quantity":"10","unit":"piece",
            "base_currency":"CHF","components":{"goods_value":{"amount":"100","currency":"CHF"}},
        }
        with patch("identity.landed_cost.fetch_fx_rate",side_effect=self.rate):
            created=self.post_json(f"/api/businesses/{self.business_id}/landed-cost-scenarios",payload)
        self.assertEqual(created.status_code,201,created.content)
        scenario_id=created.json()["scenario"]["id"]
        denied=self.outsider.get(f"/api/businesses/{self.business_id}/landed-cost-scenarios/{scenario_id}")
        self.assertEqual(denied.status_code,404)

    def test_tariff_lookup_rejects_noncanonical_iso_date(self):
        response=self.client.get(
            f"/api/businesses/{self.business_id}/tariffs/rates",
            {"destination_country":"CH","origin_country":"PK","hs_code":"630260","as_of":"20261230"})
        self.assertEqual(response.status_code,400,response.content)
        self.assertIn("ISO date",response.json()["detail"])

    def test_landed_cost_rejects_noncanonical_tariff_as_of_date(self):
        response=self.post_json(
            f"/api/businesses/{self.business_id}/landed-cost-scenarios",
            {"name":"Invalid tariff date","origin_country":"PK","destination_country":"CH",
             "quantity":"1","unit":"piece","base_currency":"CHF",
             "tariff_schedule_id":"tariff-schedule-test","tariff_as_of":"20261230",
             "components":{"goods_value":{"amount":"10","currency":"CHF"}}})
        self.assertEqual(response.status_code,400,response.content)
        self.assertIn("ISO date",response.json()["detail"])

    def test_tariff_source_registry_is_business_scoped(self):
        response=self.client.get(f"/api/businesses/{self.business_id}/tariffs/sources")
        self.assertEqual(response.status_code,200,response.content)
        self.assertIsInstance(response.json()["sources"],list)

    def test_official_tariff_specific_and_ad_valorem_components_calculate_with_fx(self):
        from .landed_cost import _calculate_tariff_duty
        rows=[
            ("CUSTOMS","Customs duty","customs_duty","ad_valorem",Decimal("5"),None,None,None,
             "Official ad-valorem component",{}),
            ("WEIGHT","Weight duty","customs_duty","specific",None,Decimal("0.5"),"USD","kg_gross",
             "Official weight-based component",{"basis":"gross weight"}),
        ]
        rates={"USD":{"rate":Decimal("0.9"),"source":"test FX","effective_date":date(2026,12,28),
                      "retrieved_at":datetime.now(timezone.utc)}}
        duty,components,missing=_calculate_tariff_duty(
            rows,Decimal("1000"),Decimal("5000"),"piece",Decimal("10"),None,rates)
        self.assertEqual(duty,Decimal("54.500000"))
        self.assertEqual(missing,[])
        self.assertEqual(components[0]["calculated_amount"],"50.000000")
        self.assertEqual(components[1]["specific_basis"],"10")
        self.assertEqual(components[1]["specific_duty_base_currency_amount"],"4.500000")
        self.assertEqual(components[1]["specific_fx"]["source"],"test FX")

    def test_official_tariff_lookup_and_landed_cost_integration(self):
        tariff_id=str(uuid.uuid4())
        class RollbackTariffFixture(Exception):
            pass
        try:
            with transaction.atomic():
                with connection.cursor() as c:
                    c.execute(
                        """UPDATE impex_tariff_source_registry
                           SET data_use_status='public_official',terms_reviewed_at=now(),
                               terms_reviewed_by='integration-test'
                           WHERE id='tariff-src-pk-fbr'""")
                    c.execute(
                        """INSERT INTO impex_tariff_schedule
                           (id,source_registry_id,source_version,jurisdiction_country,origin_country,
                            hs_code,tariff_line_code,description,effective_from,source_url,
                            legal_reference,data_status,coverage_status)
                           VALUES (%s,'tariff-src-pk-fbr','2026-27-test','PK','CN',
                                   '630260','63026000','Cotton towels','2026-07-01',
                                   'https://fbr.gov.pk/categ/laws/144','Pakistan Customs Tariff FY 2026-27',
                                   'official','complete_duty_components')""",[tariff_id])
                    c.execute(
                        """INSERT INTO impex_tariff_component
                           (id,tariff_schedule_id,component_code,component_name,component_kind,
                            rate_type,ad_valorem_pct)
                           VALUES (%s,%s,'CD','Customs duty','customs_duty','ad_valorem',10)""",
                        [str(uuid.uuid4()),tariff_id])
                lookup=self.client.get(
                    f"/api/businesses/{self.business_id}/tariffs/rates",
                    {"destination_country":"PK","origin_country":"CN","hs_code":"630260",
                     "as_of":"2026-12-30"})
                self.assertEqual(lookup.status_code,200,lookup.content)
                self.assertEqual(lookup.json()["tariff_rates"][0]["components"][0]["component_kind"],"customs_duty")
                payload={
                    "name":"Official tariff estimate","product_id":self.product_id,
                    "origin_country":"CN","destination_country":"PK","quantity":"100","unit":"piece","base_currency":"CHF",
                    "tariff_schedule_id":tariff_id,"tariff_as_of":"2026-12-30",
                    "tax_rate_pct":"0","tax_rate_source":"Test tax assumption",
                    "components":{
                        "goods_value":{"amount":"1000","currency":"CHF"},
                        "freight":{"amount":"100","currency":"CHF"},
                        "insurance":{"amount":"10","currency":"CHF"}
                    }
                }
                with patch("identity.landed_cost.fetch_fx_rate",side_effect=self.rate):
                    created=self.post_json(
                        f"/api/businesses/{self.business_id}/landed-cost-scenarios",payload)
                self.assertEqual(created.status_code,201,created.content)
                scenario=created.json()["scenario"]
                self.assertEqual(scenario["tariff_schedule_id"],tariff_id)
                self.assertEqual(scenario["result"]["import_duty"],"111.000000")
                self.assertEqual(scenario["result"]["tariff_schedule"]["source_version"],"2026-27-test")
                self.assertEqual(scenario["completeness_status"],"complete")
                raise RollbackTariffFixture()
        except RollbackTariffFixture:
            pass

    def test_tax_components_are_not_misreported_as_customs_duty(self):
        from .landed_cost import _calculate_tariff_duty
        rows=[
            ("VAT","Import VAT","import_tax","ad_valorem",Decimal("20"),None,None,None,
             "Tax rate requires jurisdiction-specific tax base",{}),
        ]
        duty,components,missing=_calculate_tariff_duty(
            rows,Decimal("1000"),Decimal("1"),"piece",None,None,{})
        self.assertIsNone(duty)
        self.assertIn("tariff_component_import_tax_jurisdiction_rule",missing)
        self.assertIsNone(components[0]["calculated_amount"])

    def test_official_tariff_missing_weight_returns_partial_duty(self):
        from .landed_cost import _calculate_tariff_duty
        rows=[
            ("WEIGHT","Weight duty","customs_duty","specific",None,Decimal("0.5"),"USD","kg_net",
             "Net weight required",{}),
        ]
        rates={"USD":{"rate":Decimal("0.9"),"source":"test FX","effective_date":date(2026,12,28),
                      "retrieved_at":datetime.now(timezone.utc)}}
        duty,components,missing=_calculate_tariff_duty(
            rows,Decimal("1000"),Decimal("5000"),"piece",None,None,rates)
        self.assertIsNone(duty)
        self.assertIn("net_weight_kg",missing)
        self.assertEqual(components[0]["calculated_amount"],"0.000000")

    def test_invalid_currency_is_rejected_without_saving_scenario(self):
        payload={
            "name":"Invalid currency","product_id":self.product_id,
            "origin_country":"PK","destination_country":"CH","quantity":"10","unit":"piece",
            "base_currency":"CHF","components":{"goods_value":{"amount":"100","currency":"ZZZ"}},
        }
        with patch("identity.landed_cost.fetch_fx_rate",side_effect=InvalidCurrency("No rate")):
            response=self.post_json(f"/api/businesses/{self.business_id}/landed-cost-scenarios",payload)
        self.assertEqual(response.status_code,400)
        with connection.cursor() as c:
            c.execute("SELECT count(*) FROM impex_landed_cost_scenario WHERE business_id=%s",[self.business_id])
            self.assertEqual(c.fetchone()[0],0)
