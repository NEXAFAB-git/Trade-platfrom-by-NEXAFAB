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
    ComtradeAuthenticationError, ComtradeQueryError, fetch_reporter_reference, fetch_partner_reference,
)
from .hmrc import (
    fetch_trade_records as fetch_hmrc_trade_records,
    HmrcUnavailable, HmrcRateLimited, HmrcQueryError,
    fetch_country_reference as fetch_hmrc_country_reference,
)
from .eurostat import (
    fetch_trade_records as fetch_eurostat_trade_records,
    EurostatUnavailable, EurostatQueryError,
)
from .census import (
    fetch_trade_records as fetch_census_trade_records,
    CensusUnavailable, CensusRateLimited, CensusAuthenticationError, CensusQueryError,
    fetch_country_reference as fetch_census_country_reference,
)
from .provider_registry import (
    list_provider_statuses, select_trade_statistics_provider, select_trade_statistics_providers, is_provider_active,
)

FLOW_CODES={"M","X","RX","RM","MIP","XIP","MOP","XOP","MIF","XIF","DX","FM"}
MAX_ANNUAL_PERIODS=5
MAX_MONTHLY_PERIODS=24


def _country_code(value,field,allow_all=False):
    if allow_all and isinstance(value,str) and value.strip().lower()=="all":
        return "all"
    if isinstance(value,bool):
        raise ValueError(f"{field} must be a numeric country code or ISO alpha-2 code.")
    raw=str(value).strip().upper()
    if re.fullmatch(r"[A-Z]{2}",raw):
        return raw
    if not raw.isdigit() or int(raw)<0 or int(raw)>9999:
        raise ValueError(f"{field} must be a numeric country code, four-digit Census CTY_CODE or ISO alpha-2 code.")
    if len(raw)==4:
        return raw
    return int(raw)


def _country_code_system(value):
    if isinstance(value,str) and re.fullmatch(r"[A-Z]{2}",value):
        return "iso2"
    if isinstance(value,str) and re.fullmatch(r"[0-9]{4}",value):
        return "census"
    return "numeric"


def _validate_country_code_pair(first,second):
    systems={_country_code_system(first),_country_code_system(second)}
    if len(systems)==1:
        return
    if systems=={"numeric","census"} and (first==842 or second==842):
        return
    raise ValueError(
        "Use matching country-code systems, except U.S. Census searches may pair reporter 842 with a four-digit CTY_CODE."
    )


def _normalize_search(data):
    direction=data.get("trade_direction")
    if direction is not None:
        if not isinstance(direction,str) or direction.strip().lower() not in {"import","export"}:
            raise ValueError("trade_direction must be import or export.")
        origin=_country_code(data.get("origin_country_code"),"origin_country_code",allow_all=True)
        destination=_country_code(data.get("destination_country_code"),"destination_country_code",allow_all=True)
        if origin=="all" and destination=="all":
            raise ValueError("Only one of origin or destination may be all.")
        _validate_country_code_pair(origin,destination)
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
        reporter=_country_code(data.get("reporter_code"),"reporter_code",allow_all=True)
        partner=_country_code(data.get("partner_code"),"partner_code",allow_all=True)
        if reporter=="all" and partner=="all":
            raise ValueError("Only one of reporter or partner may be all.")
        _validate_country_code_pair(reporter,partner)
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
    if not isinstance(periods,list) or not periods:
        raise ValueError("periods must be a non-empty list of annual years or monthly YYYY-MM periods.")
    normalized=[]
    frequency=None
    for value in periods:
        if isinstance(value,bool):
            raise ValueError("Each period must be YYYY or YYYY-MM.")
        raw=str(value)
        if re.fullmatch(r"[0-9]{4}",raw):
            item_frequency="annual"
            year=int(raw)
            if year<1988 or year>date.today().year:
                raise ValueError("Annual periods must be between 1988 and the current year.")
        elif re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",raw):
            item_frequency="monthly"
            year,month=map(int,raw.split("-"))
            if year<1988 or (year,month)>(date.today().year,date.today().month):
                raise ValueError("Monthly periods must be between 1988-01 and the current month.")
        else:
            raise ValueError("Each period must be YYYY or YYYY-MM.")
        if frequency is not None and item_frequency!=frequency:
            raise ValueError("Do not mix annual and monthly periods in one search.")
        frequency=item_frequency
        if raw in normalized:
            raise ValueError("periods must not contain duplicates.")
        normalized.append(raw)
    maximum=MAX_ANNUAL_PERIODS if frequency=="annual" else MAX_MONTHLY_PERIODS
    if len(normalized)>maximum:
        raise ValueError(f"periods may contain at most {maximum} {frequency} periods.")
    return {
        **normalized_countries,
        "reporter_code":reporter,"partner_code":partner,"flow_code":flow,
        "hs_code":hs,"periods":normalized,"period_frequency":frequency,
        "unsupported_filters":{
            key:data.get(key) for key in (
                "container_id","vessel_name","vessel_imo","vessel","shipment_status"
            ) if data.get(key) not in (None,"")
        },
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
    provider_name=metadata.get("provider","Unknown provider")
    search_id=str(uuid.uuid4())
    retrieved_at=datetime.now(timezone.utc)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_trade_intelligence_search
                   (id,business_id,created_by_user_id,filters,provider,provider_mode,status,
                    result_count,source_metadata,retrieved_at)
                   VALUES (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb,%s)""",
                [search_id,business_id,actor_id,json.dumps(filters),provider_name,metadata["provider_mode"],
                 "partial" if metadata.get("truncated") or metadata.get("provider_failures") else "complete",len(rows),
                 json.dumps(metadata),retrieved_at])
            for record in rows:
                period=str(record.get("period") or record.get("refYear") or "")
                if not re.fullmatch(r"(?:[0-9]{4}|[0-9]{4}-(?:0[1-9]|1[0-2]))",period):
                    continue
                reporter_source_code=record.get("sourceReporterCode",record.get("reporterCode"))
                partner_source_code=record.get("sourcePartnerCode",record.get("partnerCode"))
                def numeric_code(value):
                    return int(value) if value is not None and str(value).isdigit() else None
                reporter_code=numeric_code(record.get("reporterCode"))
                partner_code=numeric_code(record.get("partnerCode"))
                raw=json.dumps(record,default=str,separators=(",",":"))
                record_provider=record.get("provider") or provider_name
                cursor.execute(
                    """INSERT INTO impex_trade_statistic_record
                       (id,search_id,provider,source_record_id,period,period_frequency,
                        reporter_code,reporter_iso,partner_code,partner_iso,source_reporter_code,
                        source_partner_code,flow_code,hs_code,classification_system,classification_version,
                        source_dataset,source_revision,commodity_description,trade_value,
                        trade_value_currency,net_weight_kg,quantity,quantity_unit,estimation_flag,
                        publication_date,source_url,raw_record,retrieved_at,suppression_status,valuation_basis,
                        source_partner_name,calculated_duty_amount,dutiable_value,cif_value,charges_amount,
                        effective_duty_ratio,duty_currency,cif_currency,charges_currency,
                        duty_measure_basis,charges_measure_basis)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                               %s,%s,%s,%s,NULL,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (search_id,provider,source_record_id) DO NOTHING""",
                    [str(uuid.uuid4()),search_id,record_provider,_source_record_id(record),period,
                     "monthly" if len(period)==7 else "annual",reporter_code,record.get("reporterISO"),
                     partner_code,record.get("partnerISO"),
                     str(reporter_source_code) if reporter_source_code is not None else None,
                     str(partner_source_code) if partner_source_code is not None else None,
                     record.get("flowCode") or filters["flow_code"],
                     str(record.get("cmdCode") or record.get("productCode") or filters["hs_code"]),
                     record.get("classificationSystem","HS"),record.get("classificationVersion"),
                     metadata.get("dataset"),metadata.get("source_revision"),record.get("cmdDesc") or record.get("commodityDescription"),
                     _record_value(record.get("primaryValue",record.get("tradeValue"))),
                     record.get("tradeValueCurrency") or record.get("currency"),
                     _record_value(record.get("netWgt",record.get("netWeightKg"))),
                     _record_value(record.get("qty",record.get("quantity"))),
                     record.get("qtyUnitAbbr") or record.get("quantityUnit"),
                     record.get("legacyEstimationFlag") is True or record.get("isQtyEstimated") is True or record.get("estimationFlag") is True,
                     record.get("sourceUrl") or metadata.get("request_urls_by_period",{}).get(period,metadata.get("source_url")),
                     raw,retrieved_at,record.get("suppressionStatus","unknown"),
                     record.get("valuationBasis"),record.get("sourcePartnerName"),
                     _record_value(record.get("calculatedDuty")),_record_value(record.get("dutiableValue")),
                     _record_value(record.get("cifValue")),_record_value(record.get("chargesAmount")),
                     _record_value(record.get("effectiveDutyRatio")),record.get("dutyCurrency"),
                     record.get("cifCurrency"),record.get("chargesCurrency"),
                     record.get("dutyMeasureBasis"),record.get("chargesMeasureBasis")])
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


@require_http_methods(["GET"])
def trade_intelligence_sources(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    return JsonResponse({
        "providers":list_provider_statuses(),
        "selection":{"default":"automatic","supported":["automatic","explicit","all_eligible"]},
        "notes":[
            "Provider availability is capability- and licence-gated.",
            "A provider with an unimplemented adapter is never selected.",
            "A missing filter capability is reported; it is never silently treated as applied.",
        ],
    })


def _fetch_trade_provider(provider_code,filters):
    args={
        "reporter_code":filters["reporter_code"],
        "partner_code":filters["partner_code"],
        "flow_code":filters["flow_code"],
        "hs_code":filters["hs_code"],
        "periods":filters["periods"],
    }
    if provider_code=="hmrc_uk_trade_info":
        return fetch_hmrc_trade_records(**args)
    if provider_code=="eurostat_comext":
        return fetch_eurostat_trade_records(**args)
    if provider_code=="us_census_trade":
        return fetch_census_trade_records(**args)
    if provider_code=="un_comtrade":
        return fetch_trade_records(**args)
    raise RuntimeError("The selected trade-statistics adapter is not available.")


def _provider_failure(provider_code,exc):
    if isinstance(exc,(HmrcRateLimited,CensusRateLimited,ComtradeRateLimited)):
        status=429; retryable=True
    elif isinstance(exc,(HmrcQueryError,CensusQueryError,EurostatQueryError,ComtradeQueryError)):
        status=422; retryable=False
    elif isinstance(exc,ComtradeAuthenticationError):
        status=503; retryable=False
    elif isinstance(exc,(HmrcUnavailable,CensusUnavailable,EurostatUnavailable,ComtradeUnavailable)):
        status=503; retryable=True
    else:
        status=503; retryable=False
    return {"provider":provider_code,"status":status,"retryable":retryable,"detail":str(exc)[:500]}


@require_http_methods(["GET","POST"])
def trade_intelligence_searches(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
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
    requested_provider=data.get("provider")
    selection_mode=data.get("selection_mode")
    if requested_provider is not None and (not isinstance(requested_provider,str) or len(requested_provider)>64):
        return JsonResponse({"detail":"provider must be a supported provider code."},status=400)
    if selection_mode is None:
        selection_mode="explicit" if requested_provider else "automatic"
    if selection_mode not in {"automatic","explicit","all_eligible"}:
        return JsonResponse({"detail":"selection_mode must be automatic, explicit or all_eligible."},status=400)
    if selection_mode=="explicit" and not requested_provider:
        return JsonResponse({"detail":"provider is required when selection_mode is explicit."},status=400)
    if selection_mode!="explicit" and requested_provider:
        return JsonResponse({"detail":"provider may be supplied only with selection_mode=explicit."},status=400)
    if filters["reporter_code"]=="all" or filters["partner_code"]=="all":
        if selection_mode=="all_eligible":
            return JsonResponse({"detail":"An all-country query is supported only with a single UN Comtrade provider selection."},status=400)
        if requested_provider not in (None,"un_comtrade"):
            return JsonResponse({"detail":"All-country queries are supported only by UN Comtrade."},status=400)
        selection_mode="explicit"
        requested_provider="un_comtrade"
    if filters["reporter_code"]=="all" or filters["partner_code"]=="all":
        comtrade_status=next((item for item in list_provider_statuses("trade_statistics")
                              if item["code"]=="un_comtrade" and item["eligible"]),None)
        selected_providers=[comtrade_status] if comtrade_status else []
    elif selection_mode=="all_eligible":
        selected_providers=select_trade_statistics_providers(filters=filters)
    else:
        selected=select_trade_statistics_provider(requested_provider,filters=filters)
        selected_providers=[selected] if selected else []
    if not selected_providers:
        return JsonResponse({
            "detail":"No commercially eligible, implemented trade-statistics provider is currently enabled for this query.",
            "selection_mode":selection_mode,"requested_provider":requested_provider,
            "providers":list_provider_statuses("trade_statistics"),
        },status=503)
    try:
        enforce_rate_limit("trade_intelligence_search",request,limit=5,window_seconds=900)
    except RateLimitExceeded as exc:
        response=JsonResponse({"detail":"Trade intelligence search rate limit exceeded."},status=429)
        response["Retry-After"]=str(exc.retry_after)
        return response

    successful=[]
    failures=[]
    for provider in selected_providers:
        code=provider["code"]
        try:
            result=_fetch_trade_provider(code,filters)
            metadata=result.get("metadata",{})
            for record in result.get("records",[]):
                record["provider"]=metadata.get("provider",provider["name"])
                record["sourceUrl"]=(metadata.get("request_urls_by_period",{}).get(
                    str(record.get("period") or record.get("refYear") or ""),metadata.get("source_url")))
            successful.append((provider,result))
        except (HmrcUnavailable,HmrcRateLimited,HmrcQueryError,CensusUnavailable,CensusRateLimited,
                CensusAuthenticationError,CensusQueryError,EurostatUnavailable,EurostatQueryError,
                ComtradeUnavailable,ComtradeRateLimited,ComtradeAuthenticationError,ComtradeQueryError) as exc:
            failures.append(_provider_failure(code,exc))

    if not successful:
        failure=failures[0] if failures else {"status":503,"detail":"All selected providers failed."}
        return JsonResponse({
            "detail":"No selected trade-statistics provider returned data.",
            "provider_failures":failures,
        },status=failure["status"])

    combined_records=[]
    provider_metadata=[]
    truncated=False
    for provider,result in successful:
        metadata=result.get("metadata",{})
        truncated=truncated or bool(metadata.get("truncated"))
        provider_metadata.append({"code":provider["code"],"name":metadata.get("provider",provider["name"]),
                                  "provider_mode":metadata.get("provider_mode"),
                                  "record_count":len(result.get("records",[])),
                                  "source_url":metadata.get("source_url"),
                                  "truncated":bool(metadata.get("truncated"))})
        combined_records.extend(result.get("records",[]))
    filter_coverage={
        "applied_filters":["hs_code","trade_direction_or_flow","reporter","partner","periods"],
        "not_applied_filters":list(filters.get("unsupported_filters",{}).keys()),
        "providers":[{"provider":p["code"],"applied_filters":["hs_code","trade_flow","reporter","partner","periods"],
                       "not_applied_filters":list(filters.get("unsupported_filters",{}).keys())}
                      for p,_ in successful],
    }
    if len(successful)==1:
        result_metadata=dict(successful[0][1].get("metadata",{}))
        result_metadata["provider"]=result_metadata.get("provider",successful[0][0]["name"])
    else:
        result_metadata={"provider":"Multiple providers","provider_mode":"multi_source"}
    result_metadata.update({
        "selection_mode":selection_mode,
        "provider_results":provider_metadata,
        "provider_failures":failures,
        "filter_coverage":filter_coverage,
        "truncated":truncated,
        "record_count":len(combined_records),
    })
    if len(successful)>1:
        result_metadata["source_url"]=None
    result={"records":combined_records,"metadata":result_metadata}
    search_id=_persist_search(business_id,context["actor"]["id"],filters,result)
    with connection.cursor() as cursor:
        cursor.execute(SEARCH_SELECT+" WHERE id=%s AND business_id=%s",[search_id,business_id])
        row=cursor.fetchone()
    return JsonResponse({"search":_search_row(row),"selection_mode":selection_mode,
                         "filter_coverage":filter_coverage,"provider_failures":failures},status=201)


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
            """SELECT period,period_frequency,reporter_code,reporter_iso,partner_code,partner_iso,
                      source_reporter_code,source_partner_code,flow_code,hs_code,
                      classification_system,classification_version,source_dataset,source_revision,
                      commodity_description,trade_value,trade_value_currency,net_weight_kg,quantity,
                      quantity_unit,estimation_flag,source_url,retrieved_at,suppression_status,valuation_basis,
                      source_partner_name,calculated_duty_amount,dutiable_value,cif_value,charges_amount,
                      effective_duty_ratio,duty_currency,cif_currency,charges_currency,
                      duty_measure_basis,charges_measure_basis,provider
               FROM impex_trade_statistic_record WHERE search_id=%s
               ORDER BY period DESC,trade_value DESC NULLS LAST,id LIMIT %s OFFSET %s""",
            [search_id,size,(page-1)*size])
        records=cursor.fetchall()
    items=[{
        "period":r[0],"period_frequency":r[1],
        "reporter_code":r[2],"reporter_iso":r[3].strip() if r[3] else None,
        "partner_code":r[4],"partner_iso":r[5].strip() if r[5] else None,
        "source_reporter_code":r[6],"source_partner_code":r[7],
        "flow_code":r[8],"hs_code":r[9],"classification_system":r[10],
        "classification_version":r[11],"source_dataset":r[12],"source_revision":r[13],
        "commodity_description":r[14],
        "trade_value":str(r[15]) if r[15] is not None else None,
        "trade_value_currency":r[16].strip() if r[16] else None,
        "net_weight_kg":str(r[17]) if r[17] is not None else None,
        "quantity":str(r[18]) if r[18] is not None else None,
        "quantity_unit":r[19],"estimation_flag":r[20],"source_url":r[21],
        "retrieved_at":r[22].isoformat(),"suppression_status":r[23],
        "valuation_basis":r[24],"source_partner_name":r[25],
        "calculated_duty_amount":str(r[26]) if r[26] is not None else None,
        "dutiable_value":str(r[27]) if r[27] is not None else None,
        "cif_value":str(r[28]) if r[28] is not None else None,
        "charges_amount":str(r[29]) if r[29] is not None else None,
        "effective_duty_ratio":str(r[30]) if r[30] is not None else None,
        "duty_currency":r[31].strip() if r[31] else None,
        "cif_currency":r[32].strip() if r[32] else None,
        "charges_currency":r[33].strip() if r[33] else None,
        "duty_measure_basis":r[34],"charges_measure_basis":r[35],"provider":r[36]
    } for r in records]
    return JsonResponse({"search":_search_row(row),"records":items,
                         "pagination":{"page":page,"page_size":size,"total":total}})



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
    requested_reference_provider=request.GET.get("provider","un_comtrade")
    if requested_reference_provider in {"hmrc_uk_trade_info","eurostat_comext","us_census_trade"}:
        if not is_provider_active(requested_reference_provider):
            return JsonResponse({
                "detail":"The selected provider is not enabled or its source-use prerequisites are not recorded.",
                "provider":requested_reference_provider,
                "status":next((item for item in list_provider_statuses("trade_statistics") if item["code"]==requested_reference_provider),None),
            },status=503)
        try:
            if requested_reference_provider=="hmrc_uk_trade_info":
                enforce_rate_limit("trade_country_reference_hmrc",request,limit=5,window_seconds=900)
                reference=fetch_hmrc_country_reference()
                items=reference["items"]
                source= "HMRC UK Trade Info Country reference"
                source_url=reference["source_url"]
            elif requested_reference_provider=="us_census_trade":
                enforce_rate_limit("trade_country_reference_census",request,limit=2,window_seconds=86400)
                reference=fetch_census_country_reference()
                items=reference["items"]
                source= "U.S. Census International Trade API CTY_CODE reference"
                source_url=reference["source_url"]
            else:
                import pycountry
                from .eurostat import EU_REPORTERS
                items=[{
                    "code":country.alpha_2,
                    "source_country_code":country.alpha_2,
                    "name":country.name,
                    "iso2":country.alpha_2,
                    "iso3":country.alpha_3,
                    "provider":"eurostat_comext",
                    "is_reporter":country.alpha_2 in EU_REPORTERS,
                } for country in pycountry.countries]
                source="ISO 3166 country codes; EU-27 reporter eligibility is identified per country"
                source_url=None
            if query:
                q=query.casefold()
                items=[item for item in items if q in item["name"].casefold()
                       or q in str(item.get("code","")).casefold()
                       or q in str(item.get("source_country_code","")).casefold()
                       or q in str(item.get("iso2") or "").casefold()
                       or q in str(item.get("iso3") or "").casefold()]
            total=len(items)
            start=(page-1)*size
            return JsonResponse({
                "countries":items[start:start+size],
                "pagination":{"page":page,"page_size":size,"total":total},
                "source":source,"source_url":source_url,
                "provider":requested_reference_provider,
                "refreshed":True,"stale":False,
            })
        except RateLimitExceeded as exc:
            response=JsonResponse({"detail":"Country reference rate limit exceeded."},status=429)
            response["Retry-After"]=str(exc.retry_after)
            return response
        except HmrcRateLimited as exc:
            return JsonResponse({"detail":str(exc),"provider":"HMRC UK Trade Info"},status=429)
        except HmrcQueryError as exc:
            return JsonResponse({"detail":str(exc),"provider":"HMRC UK Trade Info"},status=422)
        except HmrcUnavailable as exc:
            return JsonResponse({"detail":str(exc),"provider":"HMRC UK Trade Info"},status=503)
        except CensusRateLimited as exc:
            return JsonResponse({"detail":str(exc),"provider":"U.S. Census"},status=429)
        except CensusAuthenticationError as exc:
            return JsonResponse({"detail":str(exc),"provider":"U.S. Census"},status=503)
        except CensusQueryError as exc:
            return JsonResponse({"detail":str(exc),"provider":"U.S. Census"},status=422)
        except CensusUnavailable as exc:
            return JsonResponse({"detail":str(exc),"provider":"U.S. Census"},status=503)
    elif requested_reference_provider!="un_comtrade":
        return JsonResponse({"detail":"Unsupported country-reference provider."},status=400)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT max(retrieved_at),count(*),
                      count(*) FILTER (WHERE source_url LIKE '%Reporters.json%'),
                      count(*) FILTER (WHERE source_url LIKE '%partnerAreas.json%')
               FROM impex_trade_country_reference"""
        )
        last_retrieved,total_cached,reporter_cached,partner_cached=cursor.fetchone()
    stale=(not last_retrieved
           or (datetime.now(timezone.utc)-last_retrieved).total_seconds()>7*86400
           or reporter_cached==0 or partner_cached==0)
    refreshed=False
    if stale and is_provider_active("un_comtrade"):
        try:
            references=[
                (fetch_reporter_reference(),"reporterCode","reporterDesc",
                 "reporterCodeIsoAlpha2","reporterCodeIsoAlpha3"),
                (fetch_partner_reference(),"partnerCode","partnerDesc",
                 "partnerCodeIsoAlpha2","partnerCodeIsoAlpha3"),
            ]
            retrieved_at=datetime.now(timezone.utc)
            with transaction.atomic():
                with connection.cursor() as cursor:
                    for reference,code_key,name_key,iso2_key,iso3_key in references:
                        for item in reference["records"]:
                            code=item.get(code_key)
                            name=item.get(name_key) or item.get("text")
                            if code is None or not isinstance(name,str) or not name.strip():
                                continue
                            iso2=(item.get(iso2_key) or "").strip().upper()
                            iso3=(item.get(iso3_key) or "").strip().upper()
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
    elif stale and total_cached==0:
        return JsonResponse({
            "detail":"No permitted country-reference provider is enabled and no cached reference data exists.",
            "providers":list_provider_statuses("trade_statistics"),
        },status=503)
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
    if not is_provider_active("un_comtrade"):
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
        if search[2] != "UN Comtrade":
            return JsonResponse({"detail":"Trade analysis is currently supported only for UN Comtrade annual records."},status=422)
        filters=_json_value(search[1])
        if filters.get("period_frequency") != "annual":
            return JsonResponse({"detail":"Trade analysis requires annual UN Comtrade records."},status=422)
        cursor.execute("SELECT count(DISTINCT trade_value_currency),min(trade_value_currency) FROM impex_trade_statistic_record WHERE search_id=%s",[search_id])
        currency_count,trade_currency=cursor.fetchone()
        if currency_count != 1 or trade_currency is None:
            return JsonResponse({"detail":"Trade analysis requires one consistent reported currency."},status=422)
        if trade_currency.strip().upper() != "USD":
            return JsonResponse({"detail":"UN Comtrade analysis currently supports USD-denominated records only."},status=422)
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
        annual.append({"period":row[0],"trade_value":_decimal_text(row[1]),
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
            "partner_name":row[2],"trade_value":_decimal_text(value),
            "share_pct":_decimal_text(_percentage(value,total_value)),
            "net_weight_kg":_decimal_text(weight),
            "value_per_kg":_decimal_text((value/weight).quantize(Decimal("0.0001")) if weight else None),
            "record_count":row[5],
            "latest_period_trade_value":_decimal_text(row[6]),
            "previous_period_trade_value":_decimal_text(row[7]) if previous_period else None,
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
            "total_trade_value":_decimal_text(total_value),
            "trade_value_currency":"USD",
            "total_net_weight_kg":_decimal_text(total_weight),
            "value_per_kg":_decimal_text((total_value/total_weight).quantize(Decimal("0.0001")) if total_weight else None),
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
