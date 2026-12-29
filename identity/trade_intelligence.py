from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page, _json_value
from .security import enforce_rate_limit, RateLimitExceeded
from .comtrade import (
    fetch_trade_records, ComtradeUnavailable, ComtradeRateLimited,
    ComtradeAuthenticationError, ComtradeQueryError, fetch_reporter_reference, fetch_partner_reference,
)

FLOW_CODES={"M","X","RX","RM","MIP","XIP","MOP","XOP","MIF","XIF","DX","FM"}
MAX_PERIODS=5



def _comtrade_data_use_authorized():
    return os.getenv("UN_COMTRADE_DATA_USE_AUTHORIZED","false").strip().lower() in {"1","true","yes"}


def _comtrade_license_required_response():
    return JsonResponse({
        "detail":"UN Comtrade data access is disabled until the platform's data-use and redistribution permissions are configured."
    },status=503)


def _country_code(value,field,allow_all=False):
    if allow_all and isinstance(value,str) and value.strip().lower()=="all":
        return "all"
    if isinstance(value,bool) or not str(value).isdigit() or int(value)<0 or int(value)>999:
        raise ValueError(f"{field} must be a UN Comtrade numeric country code or all.")
    return int(value)


def _normalize_search(data):
    direction=data.get("trade_direction")
    if direction is not None:
        if not isinstance(direction,str) or direction.strip().lower() not in {"import","export"}:
            raise ValueError("trade_direction must be import or export.")
        origin=_country_code(data.get("origin_country_code"),"origin_country_code",allow_all=True)
        destination=_country_code(data.get("destination_country_code"),"destination_country_code",allow_all=True)
        if origin==0 or destination==0 or (origin=="all" and destination=="all"):
            raise ValueError("Origin and destination must be specific country codes, not World.")
        direction=direction.strip().lower()
        # Comtrade's reporter is the exporting country for exports and importing
        # country for imports; partner is the other side of the trade flow.
        reporter,partner,flow=(origin,destination,"X") if direction=="export" else (destination,origin,"M")
        normalized_countries={
            "trade_direction":direction,"origin_country_code":origin,
            "destination_country_code":destination,
        }
    else:
        # Advanced provider-level mode is retained for explicit Comtrade flow analysis.
        reporter=_country_code(data.get("reporter_code"),"reporter_code",allow_all=True)
        partner=_country_code(data.get("partner_code"),"partner_code",allow_all=True)
        flow=data.get("flow_code")
        if not isinstance(flow,str) or flow.strip().upper() not in FLOW_CODES:
            raise ValueError("flow_code must be a supported UN Comtrade trade-flow code.")
        flow=flow.strip().upper()
        normalized_countries={}
    hs=data.get("hs_code")
    if not isinstance(hs,str) or not re.fullmatch(r"(?:TOTAL|[0-9]{2}|[0-9]{4}|[0-9]{6})",hs.strip().upper()):
        raise ValueError("hs_code must be TOTAL or a 2, 4 or 6 digit HS code.")
    hs=hs.strip().upper()
    periods=data.get("periods")
    if not isinstance(periods,list) or not 1<=len(periods)<=MAX_PERIODS:
        raise ValueError(f"periods must contain between 1 and {MAX_PERIODS} annual years.")
    normalized=[]
    for value in periods:
        if isinstance(value,bool) or not str(value).isdigit() or len(str(value))!=4:
            raise ValueError("Each period must be a four-digit year.")
        year=int(value)
        if year<1988 or year>date.today().year:
            raise ValueError("Each period must be between 1988 and the current year.")
        if str(year) in normalized:
            raise ValueError("periods must not contain duplicate years.")
        normalized.append(str(year))
    return {
        **normalized_countries,
        "reporter_code":reporter,"partner_code":partner,"flow_code":flow,
        "hs_code":hs,"periods":normalized,
    }

def _record_value(value):
    if value is None:
        return None
    try:
        result=Decimal(str(value))
        if not result.is_finite() or result<0:
            return None
        return str(result)
    except (InvalidOperation,TypeError,ValueError):
        return None


def _source_record_id(record):
    canonical=json.dumps(record,sort_keys=True,separators=(",",":"),default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _persist_search(business_id,actor_id,filters,result):
    metadata=result["metadata"]
    rows=result["records"]
    search_id=str(uuid.uuid4())
    retrieved_at=datetime.now(timezone.utc)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_trade_intelligence_search
                   (id,business_id,created_by_user_id,filters,provider,provider_mode,status,
                    result_count,source_metadata,retrieved_at)
                   VALUES (%s,%s,%s,%s::jsonb,'UN Comtrade',%s,%s,%s,%s::jsonb,%s)""",
                [search_id,business_id,actor_id,json.dumps(filters),metadata["provider_mode"],
                 "partial" if metadata.get("truncated") else "complete",len(rows),
                 json.dumps(metadata),retrieved_at])
            for record in rows:
                period=str(record.get("period") or record.get("refYear") or "")
                if not re.fullmatch(r"[0-9]{4}",period):
                    continue
                reporter_code=record.get("reporterCode")
                partner_code=record.get("partnerCode")
                if reporter_code is None or partner_code is None:
                    continue
                raw=json.dumps(record,default=str,separators=(",",":"))
                cursor.execute(
                    """INSERT INTO impex_trade_statistic_record
                       (id,search_id,provider,source_record_id,period,reporter_code,reporter_iso,
                        partner_code,partner_iso,flow_code,hs_code,commodity_description,
                        trade_value,trade_value_currency,net_weight_kg,quantity,quantity_unit,
                        estimation_flag,publication_date,source_url,raw_record,retrieved_at)
                       VALUES (%s,%s,'UN Comtrade',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'USD',%s,%s,%s,%s,NULL,
                               %s,%s::jsonb,%s)
                       ON CONFLICT (search_id,provider,source_record_id) DO NOTHING""",
                    [str(uuid.uuid4()),search_id,_source_record_id(record),period,
                     int(reporter_code),record.get("reporterISO"),int(partner_code),record.get("partnerISO"),
                     record.get("flowCode") or filters["flow_code"],str(record.get("cmdCode") or filters["hs_code"]),
                     record.get("cmdDesc"),_record_value(record.get("primaryValue")),
                     _record_value(record.get("netWgt")),_record_value(record.get("qty")),
                     record.get("qtyUnitAbbr"),record.get("legacyEstimationFlag") is True or
                     record.get("isQtyEstimated") is True,
                     metadata.get("request_urls_by_period",{}).get(period,metadata["source_url"]),raw,retrieved_at])
    return search_id


def _search_row(row):
    return {
        "id":row[0],"filters":_json_value(row[1]),"provider":row[2],
        "provider_mode":row[3],"status":row[4],"result_count":row[5],
        "source_metadata":_json_value(row[6]),"created_at":row[7].isoformat(),
        "retrieved_at":row[8].isoformat(),
    }


SEARCH_SELECT="""SELECT id,filters,provider,provider_mode,status,result_count,source_metadata,
 created_at,retrieved_at FROM impex_trade_intelligence_search"""


@require_http_methods(["GET","POST"])
def trade_intelligence_searches(request,business_id):
    permission="procurement.read"
    context,error=authorize_request(request,business_id,permission)
    if error:
        return error
    if not _comtrade_data_use_authorized():
        return _comtrade_license_required_response()
    if request.method=="GET":
        page,size=_page(request)
        if page is None:
            return JsonResponse({"detail":"page and page_size must be integers."},status=400)
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM impex_trade_intelligence_search WHERE business_id=%s",[business_id])
            total=cursor.fetchone()[0]
            cursor.execute(SEARCH_SELECT+" WHERE business_id=%s ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
                           [business_id,size,(page-1)*size])
            rows=cursor.fetchall()
        return JsonResponse({"searches":[_search_row(row) for row in rows],
                             "pagination":{"page":page,"page_size":size,"total":total}})
    data,error=_json_body(request,16384)
    if error:
        return error
    try:
        filters=_normalize_search(data)
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    try:
        enforce_rate_limit("trade_intelligence_search",request,limit=5,window_seconds=900)
    except RateLimitExceeded as exc:
        response=JsonResponse({"detail":"Trade intelligence search rate limit exceeded."},status=429)
        response["Retry-After"]=str(exc.retry_after)
        return response
    try:
        result=fetch_trade_records(
            reporter_code=filters["reporter_code"],partner_code=filters["partner_code"],
            flow_code=filters["flow_code"],hs_code=filters["hs_code"],periods=filters["periods"])
    except ComtradeRateLimited as exc:
        return JsonResponse({"detail":str(exc),"provider":"UN Comtrade","retryable":True},status=429)
    except ComtradeAuthenticationError:
        return JsonResponse({"detail":"UN Comtrade API credentials are invalid. Contact the platform administrator."},status=503)
    except ComtradeQueryError as exc:
        return JsonResponse({"detail":str(exc),"provider":"UN Comtrade"},status=422)
    except ComtradeUnavailable as exc:
        return JsonResponse({"detail":str(exc),"provider":"UN Comtrade","retryable":True},status=503)
    search_id=_persist_search(business_id,context["actor"]["id"],filters,result)
    with connection.cursor() as cursor:
        cursor.execute(SEARCH_SELECT+" WHERE id=%s AND business_id=%s",[search_id,business_id])
        row=cursor.fetchone()
    return JsonResponse({"search":_search_row(row)},status=201)


@require_http_methods(["GET"])
def trade_intelligence_search_detail(request,business_id,search_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    if not _comtrade_data_use_authorized():
        return _comtrade_license_required_response()
    page,size=_page(request)
    if page is None:
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    with connection.cursor() as cursor:
        cursor.execute(SEARCH_SELECT+" WHERE id=%s AND business_id=%s",[search_id,business_id])
        row=cursor.fetchone()
        if not row:
            return JsonResponse({"detail":"Trade intelligence search not found."},status=404)
        cursor.execute("SELECT count(*) FROM impex_trade_statistic_record WHERE search_id=%s",[search_id])
        total=cursor.fetchone()[0]
        cursor.execute(
            """SELECT period,reporter_code,reporter_iso,partner_code,partner_iso,flow_code,
                      hs_code,commodity_description,trade_value,trade_value_currency,
                      net_weight_kg,quantity,quantity_unit,estimation_flag,source_url,retrieved_at
               FROM impex_trade_statistic_record WHERE search_id=%s
               ORDER BY period DESC,trade_value DESC NULLS LAST,id LIMIT %s OFFSET %s""",
            [search_id,size,(page-1)*size])
        records=cursor.fetchall()
    items=[{
        "period":r[0],"reporter_code":r[1],"reporter_iso":r[2].strip() if r[2] else None,
        "partner_code":r[3],"partner_iso":r[4].strip() if r[4] else None,
        "flow_code":r[5],"hs_code":r[6],"commodity_description":r[7],
        "trade_value":str(r[8]) if r[8] is not None else None,
        "trade_value_currency":r[9].strip() if r[9] else None,
        "net_weight_kg":str(r[10]) if r[10] is not None else None,
        "quantity":str(r[11]) if r[11] is not None else None,
        "quantity_unit":r[12],"estimation_flag":r[13],"source_url":r[14],
        "retrieved_at":r[15].isoformat()
    } for r in records]
    return JsonResponse({"search":_search_row(row),"records":items,
                         "pagination":{"page":page,"page_size":size,"total":total}})




def _decimal_text(value):
    return str(value) if value is not None else None


def _percentage(numerator,denominator):
    if numerator is None or denominator is None or denominator==0:
        return None
    return (numerator/denominator*Decimal("100")).quantize(Decimal("0.01"))


@require_http_methods(["GET"])
def trade_intelligence_search_analysis(request,business_id,search_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    if not _comtrade_data_use_authorized():
        return _comtrade_license_required_response()
    try:
        top_n=int(request.GET.get("top_n","20"))
    except (TypeError,ValueError):
        return JsonResponse({"detail":"top_n must be an integer."},status=400)
    if not 1<=top_n<=50:
        return JsonResponse({"detail":"top_n must be between 1 and 50."},status=400)
    with connection.cursor() as cursor:
        cursor.execute(SEARCH_SELECT+" WHERE id=%s AND business_id=%s",[search_id,business_id])
        search=cursor.fetchone()
        if not search:
            return JsonResponse({"detail":"Trade intelligence search not found."},status=404)
        filters=_json_value(search[1])
        cursor.execute(
            """SELECT COALESCE(sum(trade_value),0),COALESCE(sum(net_weight_kg),0),
                      count(*),count(*) FILTER (WHERE estimation_flag=true),
                      count(*) FILTER (WHERE estimation_flag IS NULL)
               FROM impex_trade_statistic_record WHERE search_id=%s""",[search_id])
        total_value,total_weight,record_count,estimated_count,unknown_estimate_count=cursor.fetchone()
        cursor.execute(
            """SELECT period,COALESCE(sum(trade_value),0),COALESCE(sum(net_weight_kg),0),
                      count(*),count(*) FILTER (WHERE estimation_flag=true)
               FROM impex_trade_statistic_record WHERE search_id=%s
               GROUP BY period ORDER BY period""",[search_id])
        annual_rows=cursor.fetchall()
        latest_period=annual_rows[-1][0] if annual_rows else None
        previous_period=annual_rows[-2][0] if len(annual_rows)>1 and int(annual_rows[-1][0])==int(annual_rows[-2][0])+1 else None
        cursor.execute(
            """SELECT r.partner_code,r.partner_iso,
                      COALESCE(c.name,'UN Comtrade area '||r.partner_code::text),
                      COALESCE(sum(r.trade_value),0),COALESCE(sum(r.net_weight_kg),0),count(*),
                      COALESCE(sum(r.trade_value) FILTER (WHERE r.period=%s),0),
                      COALESCE(sum(r.trade_value) FILTER (WHERE r.period=%s),0)
               FROM impex_trade_statistic_record r
               LEFT JOIN impex_trade_country_reference c ON c.reporter_code=r.partner_code
               WHERE r.search_id=%s
               GROUP BY r.partner_code,r.partner_iso,c.name
               ORDER BY sum(r.trade_value) DESC NULLS LAST,r.partner_code
               LIMIT %s""",[latest_period,previous_period,search_id,top_n])
        partner_rows=cursor.fetchall()
        cursor.execute(
            """SELECT hs_code,COALESCE(max(commodity_description),''),COALESCE(sum(trade_value),0),
                      COALESCE(sum(net_weight_kg),0),count(*)
               FROM impex_trade_statistic_record WHERE search_id=%s
               GROUP BY hs_code ORDER BY sum(trade_value) DESC NULLS LAST,hs_code LIMIT %s""",
            [search_id,top_n])
        hs_rows=cursor.fetchall()
        cursor.execute(
            """SELECT quantity_unit,COALESCE(sum(quantity),0),count(*)
               FROM impex_trade_statistic_record WHERE search_id=%s AND quantity IS NOT NULL
               GROUP BY quantity_unit ORDER BY quantity_unit NULLS FIRST""",[search_id])
        quantity_rows=cursor.fetchall()

    annual=[]
    for row in annual_rows:
        annual.append({"period":row[0],"trade_value_usd":_decimal_text(row[1]),
                       "net_weight_kg":_decimal_text(row[2]),"record_count":row[3],
                       "estimated_record_count":row[4],"year_over_year_growth_pct":None,
                       "comparison_period":None})
    for index in range(1,len(annual)):
        previous=annual[index-1]
        current=annual[index]
        previous_value=Decimal(previous["trade_value_usd"])
        current_value=Decimal(current["trade_value_usd"])
        adjacent_year=int(current["period"])==int(previous["period"])+1
        current["year_over_year_growth_pct"]=_decimal_text(
            ((current_value-previous_value)/previous_value*Decimal("100")).quantize(Decimal("0.01"))
            if previous_value and adjacent_year else None)
        current["comparison_period"]=previous["period"] if adjacent_year else None

    total_value=Decimal(total_value or 0)
    total_weight=Decimal(total_weight or 0)
    partners=[]
    for row in partner_rows:
        value=Decimal(row[3] or 0)
        weight=Decimal(row[4] or 0)
        partners.append({
            "partner_code":row[0],"partner_iso":row[1].strip() if row[1] else None,
            "partner_name":row[2],"trade_value_usd":_decimal_text(value),
            "share_pct":_decimal_text(_percentage(value,total_value)),
            "net_weight_kg":_decimal_text(weight),
            "value_per_kg_usd":_decimal_text((value/weight).quantize(Decimal("0.0001")) if weight else None),
            "record_count":row[5],
            "latest_period_trade_value_usd":_decimal_text(row[6]),
            "previous_period_trade_value_usd":_decimal_text(row[7]) if previous_period else None,
            "period_growth_pct":_decimal_text(
                ((Decimal(row[6])-Decimal(row[7]))/Decimal(row[7])*Decimal("100")).quantize(Decimal("0.01"))
                if previous_period and Decimal(row[7]) else None)
        })
    hs_codes=[{"hs_code":r[0],"description":r[1],"trade_value_usd":_decimal_text(r[2]),
               "net_weight_kg":_decimal_text(r[3]),"record_count":r[4]} for r in hs_rows]
    quantity_units=[{"unit":r[0],"quantity":_decimal_text(r[1]),"record_count":r[2]} for r in quantity_rows]

    latest_growth=annual[-1]["year_over_year_growth_pct"] if annual else None
    direction=filters.get("trade_direction")
    if not direction:
        direction={"X":"export","M":"import"}.get(filters.get("flow_code"),"trade")
    market_side="destination markets" if direction=="export" else (
        "origin/supplier markets" if direction=="import" else "trade partners")
    signal="insufficient_history"
    if latest_growth is not None:
        growth=Decimal(latest_growth)
        signal="growing_trade_flow" if growth>0 else "declining_trade_flow" if growth<0 else "flat_trade_flow"
    partial=search[4]=="partial" or bool(_json_value(search[6]).get("truncated"))
    return JsonResponse({
        "search":_search_row(search),
        "summary":{
            "trade_direction":direction,"market_side":market_side,
            "total_trade_value_usd":_decimal_text(total_value),
            "total_net_weight_kg":_decimal_text(total_weight),
            "value_per_kg_usd":_decimal_text((total_value/total_weight).quantize(Decimal("0.0001")) if total_weight else None),
            "record_count":record_count,"estimated_record_count":estimated_count,
            "unknown_estimation_flag_count":unknown_estimate_count,
            "estimated_record_share_pct":_decimal_text(_percentage(Decimal(estimated_count),Decimal(record_count))) if record_count else None,
            "quantity_by_unit":quantity_units,"partial_data":partial
        },
        "annual_trend":annual,
        "top_partner_markets":partners,
        "top_hs_codes":hs_codes,
        "market_signal":{
            "signal":signal,"latest_period":annual[-1]["period"] if annual else None,
            "latest_growth_pct":latest_growth,
            "interpretation":"Historical reported trade-flow indicator only; it is not a demand forecast, supplier verification or price quote.",
            "partial_data_warning":"Partner rankings and growth indicators may be incomplete when the source result is truncated." if partial else None
        }
    })


def _reference_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


@require_http_methods(["GET"])
def trade_intelligence_country_reference(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    page,size=_page(request)
    if page is None:
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    query=request.GET.get("q","").strip()
    if len(query)>100:
        return JsonResponse({"detail":"q must be at most 100 characters."},status=400)
    include_groups=request.GET.get("include_groups","false").lower()
    if include_groups not in {"true","false"}:
        return JsonResponse({"detail":"include_groups must be true or false."},status=400)
    with connection.cursor() as cursor:
        cursor.execute("SELECT max(retrieved_at),count(*) FROM impex_trade_country_reference")
        last_retrieved,total_cached=cursor.fetchone()
    stale=not last_retrieved or (datetime.now(timezone.utc)-last_retrieved).total_seconds()>7*86400
    refreshed=False
    if stale:
        try:
            references=[fetch_reporter_reference(),fetch_partner_reference()]
            retrieved_at=datetime.now(timezone.utc)
            with transaction.atomic():
                with connection.cursor() as cursor:
                    for reference in references:
                        for item in reference["records"]:
                            code=item.get("reporterCode",item.get("partnerCode"))
                            name=(item.get("reporterDesc") or item.get("partnerDesc") or item.get("text"))
                            if code is None or not isinstance(name,str) or not name.strip():
                                continue
                            iso2=(item.get("reporterCodeIsoAlpha2") or item.get("partnerCodeIsoAlpha2") or "").strip().upper()
                            iso3=(item.get("reporterCodeIsoAlpha3") or item.get("partnerCodeIsoAlpha3") or "").strip().upper()
                            cursor.execute(
                                """INSERT INTO impex_trade_country_reference
                                   (reporter_code,name,iso2,iso3,is_group,effective_from,effective_until,
                                    source_url,retrieved_at)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                                   ON CONFLICT (reporter_code) DO UPDATE SET
                                     name=EXCLUDED.name,iso2=EXCLUDED.iso2,iso3=EXCLUDED.iso3,
                                     is_group=EXCLUDED.is_group,effective_from=EXCLUDED.effective_from,
                                     effective_until=EXCLUDED.effective_until,source_url=EXCLUDED.source_url,
                                     retrieved_at=EXCLUDED.retrieved_at""",
                                [int(code),name.strip(),iso2 if len(iso2)==2 else None,
                                 iso3 if len(iso3)==3 else None,bool(item.get("isGroup")),
                                 _reference_date(item.get("entryEffectiveDate")),
                                 _reference_date(item.get("entryExpiredDate")),
                                 reference["metadata"]["source_url"],retrieved_at])
            refreshed=True
            stale=False
        except (ComtradeUnavailable,ComtradeRateLimited,ComtradeAuthenticationError,ComtradeQueryError):
            if total_cached==0:
                return JsonResponse({"detail":"UN Comtrade country reference data is temporarily unavailable."},status=503)
            stale=True
    clauses=[]
    params=[]
    if include_groups!="true":
        clauses.append("is_group=false")
    if query:
        clauses.append("(name ILIKE %s OR iso2 ILIKE %s OR iso3 ILIKE %s OR reporter_code::text=%s)")
        params.extend([f"%{query}%"]*3+[query])
    where=(" WHERE "+" AND ".join(clauses)) if clauses else ""
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM impex_trade_country_reference"+where,params)
        total=cursor.fetchone()[0]
        cursor.execute(
            """SELECT reporter_code,name,iso2,iso3,is_group,effective_from,effective_until,
                      source_url,retrieved_at
               FROM impex_trade_country_reference"""+where+
            " ORDER BY is_group,name,reporter_code LIMIT %s OFFSET %s",
            [*params,size,(page-1)*size])
        rows=cursor.fetchall()
    countries=[{
        "code":r[0],"name":r[1],"iso2":r[2].strip() if r[2] else None,
        "iso3":r[3].strip() if r[3] else None,"is_group":r[4],
        "effective_from":r[5].isoformat() if r[5] else None,
        "effective_until":r[6].isoformat() if r[6] else None,
        "source_url":r[7],"retrieved_at":r[8].isoformat()
    } for r in rows]
    return JsonResponse({
        "countries":countries,"pagination":{"page":page,"page_size":size,"total":total},
        "source":"UN Comtrade official reporter and partner-area reference tables",
        "refreshed":refreshed,"stale":stale,
        "last_retrieved_at":last_retrieved.isoformat() if last_retrieved and not refreshed else
                            datetime.now(timezone.utc).isoformat() if refreshed else None
    })
