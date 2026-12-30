from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import connection, transaction, IntegrityError
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page, _json_value
from .fx import fetch_fx_rate, FXRateUnavailable, InvalidCurrency


CALCULATION_VERSION = "1.0.0"
MONEY_QUANTUM = Decimal("0.000001")
FX_QUANTUM = Decimal("0.000000000001")
MAX_MONEY = Decimal("999999999999.999999")
COMPONENT_TYPES = ("goods_value", "freight", "insurance", "handling", "other_charges")
INCOTERMS = {"EXW","FCA","FAS","FOB","CFR","CIF","CPT","CIP","DAP","DPU","DDP"}


def _decimal(value, field, *, positive=False, maximum=Decimal("999999999999.999999")):
    try:
        amount = Decimal(str(value))
        if (not amount.is_finite() or amount < 0 or (positive and amount <= 0)
                or amount > maximum or amount != amount.quantize(MONEY_QUANTUM)):
            raise InvalidOperation
        return amount
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} must be a valid {'positive ' if positive else ''}number with at most 6 decimal places.")


def _bounded_money(value, field):
    try:
        result=Decimal(value).quantize(MONEY_QUANTUM,rounding=ROUND_HALF_UP)
    except (InvalidOperation,TypeError,ValueError) as exc:
        raise ValueError(f"{field} exceeds supported precision.") from exc
    if not result.is_finite() or result<0 or result>MAX_MONEY:
        raise ValueError(f"{field} exceeds the supported monetary range.")
    return result


def _percent(value, field):
    if value is None:
        return None
    return _decimal(value, field, maximum=Decimal("100"))


def _currency(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{3}", value.strip()):
        raise ValueError(f"{field} must be a three-letter currency code.")
    return value.strip().upper()


def _country(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{2}", value.strip()):
        raise ValueError(f"{field} must be a two-letter country code.")
    return value.strip().upper()


def _iso_date(value):
    return value.isoformat() if value else None


def _calculate_tariff_duty(rows,customs_value,quantity,unit,gross_weight,net_weight,rates):
    results=[]
    missing=[]
    total=Decimal("0")
    for row in rows:
        code,name,component_kind,rate_type,ad_valorem,specific_amount,currency,specific_unit,notes,basis_json=row
        ad_amount=Decimal("0")
        specific_base=Decimal("0")
        specific_converted=Decimal("0")
        fx_rate=None
        fx_metadata=None
        specific_basis=None
        if component_kind!="customs_duty":
            missing.append("tariff_component_"+component_kind+"_jurisdiction_rule")
            results.append({
                "code":code,"name":name,"component_kind":component_kind,"rate_type":rate_type,
                "ad_valorem_pct":str(ad_valorem) if ad_valorem is not None else None,
                "ad_valorem_amount":None,
                "specific_rate_amount":str(specific_amount) if specific_amount is not None else None,
                "specific_rate_currency":currency.strip() if currency else None,
                "specific_unit":specific_unit,"specific_basis":None,
                "specific_base_amount":None,"specific_duty_base_currency_amount":None,
                "specific_fx":None,"calculated_amount":None,"source_notes":notes,
                "calculation_basis":_json_value(basis_json)
            })
            continue
        if rate_type in {"ad_valorem","compound"}:
            if customs_value is None:
                missing.append("customs_value")
            else:
                ad_amount=_bounded_money(customs_value*ad_valorem/Decimal("100"),"tariff_ad_valorem")
        if rate_type in {"specific","compound"}:
            if specific_unit=="kg_gross":
                basis=gross_weight
                missing_name="gross_weight_kg"
            elif specific_unit=="100kg_gross":
                basis=gross_weight/Decimal("100") if gross_weight is not None else None
                missing_name="gross_weight_kg"
            elif specific_unit=="kg_net":
                basis=net_weight
                missing_name="net_weight_kg"
            elif specific_unit=="100kg_net":
                basis=net_weight/Decimal("100") if net_weight is not None else None
                missing_name="net_weight_kg"
            elif specific_unit=="piece":
                basis=quantity if unit.strip().lower() in {"piece","pieces","pcs","unit","units"} else None
                missing_name="quantity_unit_piece"
            elif specific_unit=="litre":
                basis=quantity if unit.strip().lower() in {"litre","litres","liter","liters","l"} else None
                missing_name="quantity_unit_litre"
            else:
                basis=None
                missing_name="specific_unit_"+str(specific_unit)
            specific_basis=basis
            if basis is None:
                missing.append(missing_name)
            else:
                specific_base=_bounded_money(specific_amount*basis,"tariff_specific_base")
                fx=rates[currency.strip()]
                fx_rate=fx["rate"].quantize(FX_QUANTUM,rounding=ROUND_HALF_UP)
                if not fx_rate.is_finite() or fx_rate<=0:
                    raise ValueError("Tariff specific-duty FX rate is invalid.")
                specific_converted=_bounded_money(specific_base*fx_rate,"tariff_specific_duty")
                fx_metadata={
                    "currency":currency.strip(),"rate":str(fx_rate),"source":fx["source"],
                    "effective_date":_iso_date(fx["effective_date"]),
                    "retrieved_at":fx["retrieved_at"].isoformat()
                }
        elif rate_type=="unknown":
            missing.append("tariff_rate_"+code)
        component_amount=_bounded_money(ad_amount+specific_converted,"tariff_component")
        total=_bounded_money(total+component_amount,"tariff_duty_total")
        results.append({
            "code":code,"name":name,"component_kind":component_kind,"rate_type":rate_type,
            "ad_valorem_pct":str(ad_valorem) if ad_valorem is not None else None,
            "ad_valorem_amount":str(ad_amount),
            "specific_rate_amount":str(specific_amount) if specific_amount is not None else None,
            "specific_rate_currency":currency.strip() if currency else None,
            "specific_unit":specific_unit,
            "specific_basis":str(specific_basis) if specific_basis is not None else None,
            "specific_base_amount":str(specific_base),
            "specific_duty_base_currency_amount":str(specific_converted),
            "specific_fx":fx_metadata,
            "calculated_amount":str(component_amount),"source_notes":notes,
            "calculation_basis":_json_value(basis_json)
        })
    return (None if missing else total),results,sorted(set(missing))


def _scenario_row(row):
    return {
        "id":row[0],"name":row[1],"product_id":row[2],"hs_code_id":row[3],
        "origin_country":row[4].strip(),"destination_country":row[5].strip(),
        "quantity":str(row[6]),"unit":row[7],"base_currency":row[8].strip(),
        "incoterm":row[9],"duty_rate_pct":str(row[10]) if row[10] is not None else None,
        "tax_rate_pct":str(row[11]) if row[11] is not None else None,
        "calculation_version":row[12],"completeness_status":row[13],
        "missing_inputs":_json_value(row[14]),"result":_json_value(row[15]),
        "created_at":row[16].isoformat(),
        "tariff_schedule_id":row[17],
        "gross_weight_kg":str(row[18]) if row[18] is not None else None,
        "net_weight_kg":str(row[19]) if row[19] is not None else None,
    }


SCENARIO_SELECT = """SELECT id,name,product_id,hs_code_id,origin_country,destination_country,
 quantity,unit,base_currency,incoterm,duty_rate_pct,tax_rate_pct,calculation_version,
 completeness_status,missing_inputs,result_snapshot,created_at,tariff_schedule_id,gross_weight_kg,net_weight_kg
 FROM impex_landed_cost_scenario"""


def _components_for(scenario_id, base_currency):
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT component_type,amount,currency,fx_rate,base_amount,fx_source,
                      fx_effective_date,fx_retrieved_at,calculation_basis
               FROM impex_landed_cost_component WHERE scenario_id=%s
               ORDER BY component_type""",[scenario_id])
        rows=cursor.fetchall()
    return [{
        "type":r[0],"amount":str(r[1]),"currency":r[2].strip(),"fx_rate":str(r[3]),
        "base_amount":str(r[4]),"base_currency":base_currency,"fx_source":r[5],
        "fx_effective_date":_iso_date(r[6]),"fx_retrieved_at":r[7].isoformat(),
        "calculation_basis":_json_value(r[8]),
    } for r in rows]


@require_http_methods(["GET", "POST"])
def landed_cost_collection(request, business_id):
    permission="procurement.read" if request.method=="GET" else "procurement.write"
    context,error=authorize_request(request,business_id,permission)
    if error:
        return error
    if request.method=="GET":
        page,size=_page(request)
        if page is None:
            return JsonResponse({"detail":"page and page_size must be integers."},status=400)
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM impex_landed_cost_scenario WHERE business_id=%s",[business_id])
            total=cursor.fetchone()[0]
            cursor.execute(SCENARIO_SELECT+" WHERE business_id=%s ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
                           [business_id,size,(page-1)*size])
            rows=cursor.fetchall()
        return JsonResponse({"scenarios":[_scenario_row(r) for r in rows],
                             "pagination":{"page":page,"page_size":size,"total":total}})

    data,error=_json_body(request,32768)
    if error:
        return error
    name=data.get("name")
    if not isinstance(name,str) or not name.strip() or len(name.strip())>160:
        return JsonResponse({"detail":"name is required and must be at most 160 characters."},status=400)
    try:
        origin=_country(data.get("origin_country"),"origin_country")
        destination=_country(data.get("destination_country"),"destination_country")
        base_currency=_currency(data.get("base_currency"),"base_currency")
        quantity=_decimal(data.get("quantity"),"quantity",positive=True)
        duty_rate=_percent(data.get("duty_rate_pct"),"duty_rate_pct")
        tax_rate=_percent(data.get("tax_rate_pct"),"tax_rate_pct")
        gross_weight=_decimal(data.get("gross_weight_kg"),"gross_weight_kg",positive=True) if data.get("gross_weight_kg") is not None else None
        net_weight=_decimal(data.get("net_weight_kg"),"net_weight_kg",positive=True) if data.get("net_weight_kg") is not None else None
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    tariff_schedule_id=data.get("tariff_schedule_id")
    if tariff_schedule_id is not None and (not isinstance(tariff_schedule_id,str) or not tariff_schedule_id.strip() or len(tariff_schedule_id)>128):
        return JsonResponse({"detail":"tariff_schedule_id must be a valid string or null."},status=400)
    tariff_schedule_id=tariff_schedule_id.strip() if isinstance(tariff_schedule_id,str) else None
    if tariff_schedule_id and duty_rate is not None:
        return JsonResponse({"detail":"Use either tariff_schedule_id or a user duty_rate_pct, not both."},status=400)
    tariff_as_of_value=data.get("tariff_as_of")
    if tariff_as_of_value is not None and (
        not isinstance(tariff_as_of_value,str)
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",tariff_as_of_value)
    ):
        return JsonResponse({"detail":"tariff_as_of must be an ISO date (YYYY-MM-DD)."},status=400)
    try:
        tariff_as_of=date.fromisoformat(tariff_as_of_value) if tariff_as_of_value else date.today()
    except ValueError:
        return JsonResponse({"detail":"tariff_as_of must be a valid calendar date."},status=400)
    unit=data.get("unit")
    if not isinstance(unit,str) or not unit.strip() or len(unit.strip())>32:
        return JsonResponse({"detail":"unit is required and must be at most 32 characters."},status=400)
    incoterm=data.get("incoterm")
    if incoterm is not None:
        if not isinstance(incoterm,str) or incoterm.upper() not in INCOTERMS:
            return JsonResponse({"detail":"Unsupported Incoterm."},status=400)
        incoterm=incoterm.upper()
    product_id=data.get("product_id")
    hs_code_id=data.get("hs_code_id")
    if product_id is not None and not isinstance(product_id,str):
        return JsonResponse({"detail":"product_id must be a string or null."},status=400)
    if hs_code_id is not None and not isinstance(hs_code_id,str):
        return JsonResponse({"detail":"hs_code_id must be a string or null."},status=400)
    if not product_id and not hs_code_id:
        return JsonResponse({"detail":"product_id or hs_code_id is required for a landed-cost scenario."},status=400)
    components=data.get("components")
    if not isinstance(components,dict) or "goods_value" not in components or set(components)-set(COMPONENT_TYPES):
        return JsonResponse({"detail":"components must include goods_value and may include freight, insurance, handling and other_charges."},status=400)
    normalized={}
    try:
        for component_type,raw in components.items():
            if not isinstance(raw,dict) or set(raw)!={"amount","currency"}:
                raise ValueError(f"{component_type} must contain amount and currency only.")
            amount=_decimal(raw["amount"],component_type,positive=(component_type=="goods_value"))
            currency=_currency(raw["currency"],f"{component_type}.currency")
            normalized[component_type]={"amount":amount,"currency":currency}
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    if duty_rate is not None and (not isinstance(data.get("duty_rate_source","user_assumption"),str) or len(data.get("duty_rate_source","user_assumption"))>300):
        return JsonResponse({"detail":"duty_rate_source must be a short string."},status=400)
    if tax_rate is not None and (not isinstance(data.get("tax_rate_source","user_assumption"),str) or len(data.get("tax_rate_source","user_assumption"))>300):
        return JsonResponse({"detail":"tax_rate_source must be a short string."},status=400)
    duty_source=(data.get("duty_rate_source") or "user_assumption") if duty_rate is not None else None
    tax_source=(data.get("tax_rate_source") or "user_assumption") if tax_rate is not None else None
    with connection.cursor() as cursor:
        if product_id:
            cursor.execute("SELECT 1 FROM impex_product WHERE id=%s AND is_active=true",[product_id])
            if not cursor.fetchone():
                return JsonResponse({"detail":"Active catalog product not found."},status=404)
        if hs_code_id:
            cursor.execute("SELECT 1 FROM impex_hs_code WHERE id=%s AND is_active=true",[hs_code_id])
            if not cursor.fetchone():
                return JsonResponse({"detail":"Active HS code not found."},status=404)

    tariff_schedule=None
    tariff_components=[]
    tariff_snapshot=None
    if tariff_schedule_id:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT t.id,t.jurisdiction_country,t.origin_country,t.hs_code,t.tariff_line_code,
                          t.description,t.effective_from,t.effective_until,t.source_url,t.legal_reference,
                          t.data_status,t.coverage_status,t.source_version,s.name,s.data_use_status,
                          s.terms_evidence_url
                   FROM impex_tariff_schedule t
                   JOIN impex_tariff_source_registry s ON s.id=t.source_registry_id
                   WHERE t.id=%s AND s.is_active=true""",[tariff_schedule_id])
            tariff_schedule=cursor.fetchone()
            if not tariff_schedule:
                return JsonResponse({"detail":"Official tariff schedule not found."},status=404)
            if tariff_schedule[1].strip()!=destination or (tariff_schedule[2] and tariff_schedule[2].strip()!=origin):
                return JsonResponse({"detail":"Tariff schedule jurisdiction or origin does not match this scenario."},status=409)
            if tariff_schedule[6]>tariff_as_of or (tariff_schedule[7] and tariff_schedule[7]<tariff_as_of):
                return JsonResponse({"detail":"Tariff schedule is not effective on tariff_as_of."},status=409)
            if tariff_schedule[10]=="manual_review" or tariff_schedule[14] not in {"public_official","attribution_required"}:
                return JsonResponse({"detail":"Tariff source or record is not cleared for calculation."},status=409)
            cursor.execute(
                """SELECT component_code,component_name,component_kind,rate_type,ad_valorem_pct,
                          specific_amount,specific_currency,specific_unit,source_notes,calculation_basis
                   FROM impex_tariff_component WHERE tariff_schedule_id=%s
                   ORDER BY component_code""",[tariff_schedule_id])
            tariff_components=cursor.fetchall()
            if not tariff_components:
                return JsonResponse({"detail":"Tariff schedule has no duty components."},status=409)
            catalog_code=None
            if hs_code_id:
                cursor.execute("SELECT code FROM impex_hs_code WHERE id=%s",[hs_code_id])
                hs_row=cursor.fetchone()
                catalog_code=hs_row[0] if hs_row else None
            elif product_id:
                cursor.execute(
                    """SELECT h.code FROM impex_product p
                       JOIN impex_hs_code h ON h.id=p.hs_code_id WHERE p.id=%s""",[product_id])
                hs_row=cursor.fetchone()
                catalog_code=hs_row[0] if hs_row else None
            if catalog_code:
                catalog_digits=re.sub(r"[^0-9]","",catalog_code)
                tariff_codes=[re.sub(r"[^0-9]","",tariff_schedule[3]),
                              re.sub(r"[^0-9]","",tariff_schedule[4])]
                if not any(t and (t.startswith(catalog_digits) or catalog_digits.startswith(t)) for t in tariff_codes):
                    return JsonResponse({"detail":"Tariff line does not match the selected catalog HS code."},status=409)
        tariff_snapshot={
            "id":tariff_schedule[0],"source_name":tariff_schedule[13],
            "source_data_use_status":tariff_schedule[14],"source_terms_evidence_url":tariff_schedule[15],
            "source_version":tariff_schedule[12],"jurisdiction_country":tariff_schedule[1].strip(),
            "origin_country":tariff_schedule[2].strip() if tariff_schedule[2] else None,
            "hs_code":tariff_schedule[3],"tariff_line_code":tariff_schedule[4],
            "description":tariff_schedule[5],"effective_from":tariff_schedule[6].isoformat(),
            "effective_until":tariff_schedule[7].isoformat() if tariff_schedule[7] else None,
            "source_url":tariff_schedule[8],"legal_reference":tariff_schedule[9],
            "data_status":tariff_schedule[10],"coverage_status":tariff_schedule[11],
            "as_of":tariff_as_of.isoformat(),
            "components":[{
                "code":r[0],"name":r[1],"component_kind":r[2],"rate_type":r[3],
                "ad_valorem_pct":str(r[4]) if r[4] is not None else None,
                "specific_amount":str(r[5]) if r[5] is not None else None,
                "specific_currency":r[6].strip() if r[6] else None,
                "specific_unit":r[7],"source_notes":r[8],"calculation_basis":_json_value(r[9])
            } for r in tariff_components]
        }

    if tariff_schedule:
        duty_source=f"{tariff_schedule[13]} source version {tariff_schedule[12]}"

    # Obtain and persist one reference rate per distinct input currency.
    rates={}
    fx_currencies={v["currency"] for v in normalized.values()}
    if tariff_schedule:
        fx_currencies.update(
            r[6].strip() for r in tariff_components
            if r[6] and r[3] in {"specific","compound"} and r[2]=="customs_duty"
        )
    try:
        for currency in sorted(fx_currencies):
            rates[currency]=fetch_fx_rate(currency,base_currency)
    except InvalidCurrency as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    except FXRateUnavailable as exc:
        return JsonResponse({"detail":str(exc),"code":"fx_provider_unavailable"},status=503)

    try:
        base_amounts={}
        for component_type,value in normalized.items():
            rate=rates[value["currency"]]["rate"].quantize(FX_QUANTUM,rounding=ROUND_HALF_UP)
            if not rate.is_finite() or rate<=0 or rate>Decimal("999999999999.999999999999"):
                raise ValueError("FX rate is outside the supported precision.")
            rates[value["currency"]]["rate"]=rate
            base_amounts[component_type]=_bounded_money(value["amount"]*rate,component_type)
        customs_value=None
        if all(k in base_amounts for k in ("goods_value","freight","insurance")):
            customs_value=_bounded_money(sum((base_amounts[k] for k in ("goods_value","freight","insurance")),Decimal("0")),"customs_value")
        tariff_component_results=[]
        tariff_duty_missing=[]
        duty=None
        if tariff_schedule:
            duty,tariff_component_results,tariff_duty_missing=_calculate_tariff_duty(
                tariff_components,customs_value,quantity,unit,gross_weight,net_weight,rates)
        elif customs_value is not None and duty_rate is not None:
            duty=_bounded_money(customs_value*duty_rate/Decimal("100"),"import_duty")
        tax=None
        if customs_value is not None and duty is not None and tax_rate is not None:
            tax=_bounded_money((customs_value+duty)*tax_rate/Decimal("100"),"import_tax")
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    missing=[]
    for key in ("freight","insurance"):
        if key not in normalized:
            missing.append(key)
    if duty_rate is None and not tariff_schedule:
        missing.append("duty_rate_pct")
    if tariff_schedule:
        missing.extend(tariff_duty_missing)
        if tariff_schedule[11]!="complete_duty_components":
            missing.append("tariff_component_coverage")
    if tax_rate is None:
        missing.append("tax_rate_pct")
    if customs_value is None:
        missing.append("customs_value")
    if duty is None:
        missing.append("import_duty")
    if tax is None:
        missing.append("import_tax")
    missing=sorted(set(missing))
    known_total=sum(base_amounts.values(),Decimal("0"))+(duty or Decimal("0"))+(tax or Decimal("0"))
    try:
        known_total=_bounded_money(known_total,"known_subtotal")
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    complete=not missing
    result={
        "currency":base_currency,"calculation_version":CALCULATION_VERSION,
        "customs_value":str(customs_value) if customs_value is not None else None,
        "import_duty":str(duty) if duty is not None else None,
        "import_tax":str(tax) if tax is not None else None,
        "tariff_schedule":tariff_snapshot,
        "tariff_duty_components":tariff_component_results,
        "known_subtotal":str(known_total),
        "estimated_total":str(known_total) if complete else None,
        "completeness_status":"complete" if complete else "partial",
        "missing_inputs":missing,
        "formula":{
            "customs_value":"goods_value + freight + insurance",
            "import_duty":"official tariff components (ad-valorem and/or specific duty) when tariff_schedule_id is supplied; otherwise customs_value * duty_rate_pct / 100",
            "import_tax":"(customs_value + import_duty) * tax_rate_pct / 100",
            "known_subtotal":"all supplied cost components + calculated duty and tax",
        },
        "limitations":[
            "This is an indicative estimate, not a customs assessment or binding tariff ruling.",
            "When an official tariff schedule is selected, the result uses the stored source-backed components and records source version, effective date and coverage; this remains an indicative estimate, not a binding customs assessment.",
            "A tariff schedule marked partial or base_duty_only is not treated as a complete duty calculation; missing tariff coverage is reported.",
            "Specific-duty components require their declared gross/net weight or quantity basis and a currency conversion rate.",
            "The tax-base formula is a generic estimate and must be checked against destination-country law.",
            "Incoterm is recorded for context and does not change this calculation formula.",
            "Freight and insurance are required to complete the generic customs-value calculation.",
        ],
    }
    input_snapshot={
        "name":name.strip(),"product_id":product_id,"hs_code_id":hs_code_id,
        "origin_country":origin,"destination_country":destination,"quantity":str(quantity),
        "unit":unit.strip(),"base_currency":base_currency,"incoterm":incoterm,
        "duty_rate_pct":str(duty_rate) if duty_rate is not None else None,
        "duty_rate_source":duty_source,"tax_rate_pct":str(tax_rate) if tax_rate is not None else None,
        "tax_rate_source":tax_source,"tariff_schedule_id":tariff_schedule_id,
        "tariff_as_of":tariff_as_of.isoformat(),
        "gross_weight_kg":str(gross_weight) if gross_weight is not None else None,
        "net_weight_kg":str(net_weight) if net_weight is not None else None,
        "tariff_schedule_snapshot":tariff_snapshot,
        "components":{k:{"amount":str(v["amount"]),"currency":v["currency"],
                         "fx_rate":str(rates[v["currency"]]["rate"]),
                         "fx_source":rates[v["currency"]]["source"],
                         "fx_effective_date":_iso_date(rates[v["currency"]]["effective_date"]),
                         "fx_retrieved_at":rates[v["currency"]]["retrieved_at"].isoformat()}
                      for k,v in normalized.items()},
    }
    scenario_id=str(uuid.uuid4())
    retrieved_at=datetime.now(timezone.utc)
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO impex_landed_cost_scenario
                       (id,business_id,created_by_user_id,name,product_id,hs_code_id,origin_country,
                        destination_country,quantity,unit,base_currency,incoterm,duty_rate_pct,
                        duty_rate_source,tax_rate_pct,tax_rate_source,calculation_version,
                        completeness_status,missing_inputs,input_snapshot,result_snapshot,
                        tariff_schedule_id,gross_weight_kg,net_weight_kg)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s)""",
                    [scenario_id,business_id,context["actor"]["id"],name.strip(),product_id,hs_code_id,
                     origin,destination,quantity,unit.strip(),base_currency,incoterm,duty_rate,duty_source,
                     tax_rate,tax_source,CALCULATION_VERSION,result["completeness_status"],
                     json.dumps(missing),json.dumps(input_snapshot,sort_keys=True),json.dumps(result,sort_keys=True),
                     tariff_schedule_id,gross_weight,net_weight])
                for component_type,value in normalized.items():
                    rate=rates[value["currency"]]
                    cursor.execute(
                        """INSERT INTO impex_landed_cost_component
                           (id,scenario_id,component_type,amount,currency,fx_rate,base_amount,
                            fx_source,fx_effective_date,fx_retrieved_at,calculation_basis)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                        [str(uuid.uuid4()),scenario_id,component_type,value["amount"],value["currency"],
                         rate["rate"],base_amounts[component_type],rate["source"],rate["effective_date"],
                         rate["retrieved_at"],json.dumps({"kind":"input_component"})])
                derived=[]
                if customs_value is not None:
                    derived.append(("customs_value",customs_value,{"formula":result["formula"]["customs_value"]}))
                if duty is not None:
                    derived.append(("import_duty",duty,{"rate_pct":str(duty_rate),"source":duty_source}))
                if tax is not None:
                    derived.append(("import_tax",tax,{"rate_pct":str(tax_rate),"source":tax_source,
                        "tax_base":str(customs_value+duty)}))
                for component_type,amount,basis in derived:
                    cursor.execute(
                        """INSERT INTO impex_landed_cost_component
                           (id,scenario_id,component_type,amount,currency,fx_rate,base_amount,
                            fx_source,fx_effective_date,fx_retrieved_at,calculation_basis)
                           VALUES (%s,%s,%s,%s,%s,1,%s,'IMPEX calculation v1.0.0',%s,%s,%s::jsonb)""",
                        [str(uuid.uuid4()),scenario_id,component_type,amount,base_currency,amount,
                         date.today(),retrieved_at,json.dumps(basis,sort_keys=True)])
                cursor.execute(
                    """INSERT INTO impex_audit_event
                       (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                       VALUES (%s,%s,%s,'finance.landed_cost_scenario_created','landed_cost_scenario',%s,%s,%s::jsonb)""",
                    [str(uuid.uuid4()),context["actor"]["id"],business_id,scenario_id,
                     request.META.get("REMOTE_ADDR"),json.dumps({"completeness_status":result["completeness_status"],
                     "base_currency":base_currency,"component_count":len(normalized)})])
                cursor.execute(SCENARIO_SELECT+" WHERE id=%s",[scenario_id])
                row=cursor.fetchone()
    except IntegrityError:
        return JsonResponse({"detail":"Landed-cost scenario could not be saved."},status=409)
    response=_scenario_row(row)
    response["components"]=_components_for(scenario_id,base_currency)
    return JsonResponse({"scenario":response},status=201)


@require_http_methods(["GET"])
def landed_cost_detail(request,business_id,scenario_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(SCENARIO_SELECT+" WHERE id=%s AND business_id=%s",[scenario_id,business_id])
        row=cursor.fetchone()
    if not row:
        return JsonResponse({"detail":"Landed-cost scenario not found."},status=404)
    scenario=_scenario_row(row)
    scenario["components"]=_components_for(scenario_id,scenario["base_currency"])
    return JsonResponse({"scenario":scenario})
