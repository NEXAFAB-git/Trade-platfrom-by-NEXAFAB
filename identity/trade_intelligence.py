from __future__ import annotations

import hashlib
import json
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
    ComtradeAuthenticationError, ComtradeQueryError,
)

FLOW_CODES={"M","X","RX","RM","MIP","XIP","MOP","XOP","MIF","XIF","DX","FM"}
MAX_PERIODS=5


def _country_code(value,field):
    if isinstance(value,bool) or not str(value).isdigit() or int(value)<0 or int(value)>999:
        raise ValueError(f"{field} must be a valid UN Comtrade numeric country code.")
    return int(value)


def _normalize_search(data):
    direction=data.get("trade_direction")
    if direction is not None:
        if not isinstance(direction,str) or direction.strip().lower() not in {"import","export"}:
            raise ValueError("trade_direction must be import or export.")
        origin=_country_code(data.get("origin_country_code"),"origin_country_code")
        destination=_country_code(data.get("destination_country_code"),"destination_country_code")
        if origin==0 or destination==0:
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
        reporter=_country_code(data.get("reporter_code"),"reporter_code")
        partner=_country_code(data.get("partner_code"),"partner_code")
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
