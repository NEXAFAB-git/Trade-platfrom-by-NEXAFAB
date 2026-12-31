from __future__ import annotations

import re
from datetime import date

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request


def _country_code(value,field):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z]{2}",value.strip()):
        raise ValueError(f"{field} must be a two-letter country code.")
    return value.strip().upper()


def _as_of(value):
    if not value:
        return date.today()
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError("as_of must be an ISO date (YYYY-MM-DD).")
    try:
        parsed=date.fromisoformat(value)
    except ValueError:
        raise ValueError("as_of must be a valid calendar date.")
    if parsed.isoformat()!=value:
        raise ValueError("as_of must be an ISO date (YYYY-MM-DD).")
    return parsed


@require_http_methods(["GET"])
def tariff_source_registry(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT code,name,jurisdiction_country,source_url,data_use_status,
                      terms_evidence_url,terms_reviewed_at,terms_reviewed_by,source_notes,
                      last_checked_at
               FROM impex_tariff_source_registry WHERE is_active=true
               ORDER BY jurisdiction_country,name""")
        rows=cursor.fetchall()
    return JsonResponse({"sources":[{
        "code":r[0],"name":r[1],"jurisdiction_country":r[2].strip(),"source_url":r[3],
        "data_use_status":r[4],"terms_evidence_url":r[5],
        "terms_reviewed_at":r[6].isoformat() if r[6] else None,
        "terms_reviewed_by":r[7],"source_notes":r[8],
        "last_checked_at":r[9].isoformat() if r[9] else None
    } for r in rows]})


@require_http_methods(["GET"])
def tariff_rate_lookup(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    try:
        destination=_country_code(request.GET.get("destination_country",""),"destination_country")
        origin=_country_code(request.GET.get("origin_country",""),"origin_country") if request.GET.get("origin_country") else None
        as_of=_as_of(request.GET.get("as_of"))
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    hs_code=request.GET.get("hs_code","").strip()
    tariff_line=request.GET.get("tariff_line_code","").strip()
    if bool(hs_code)==bool(tariff_line):
        return JsonResponse({"detail":"Provide exactly one of hs_code or tariff_line_code."},status=400)
    code=hs_code or tariff_line
    if not re.fullmatch(r"[0-9]{2,10}",code):
        return JsonResponse({"detail":"Tariff codes must contain 2-10 digits."},status=400)
    try:
        limit=int(request.GET.get("limit","50"))
    except (TypeError,ValueError):
        return JsonResponse({"detail":"limit must be an integer."},status=400)
    if not 1<=limit<=100:
        return JsonResponse({"detail":"limit must be between 1 and 100."},status=400)
    code_clause="(t.hs_code=%s OR t.tariff_line_code LIKE %s)" if hs_code else "t.tariff_line_code=%s"
    params=[destination,as_of,as_of,code,code+"%"] if hs_code else [destination,as_of,as_of,code]
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT t.id,t.source_version,t.jurisdiction_country,t.origin_country,t.hs_code,
                      t.tariff_line_code,t.description,t.effective_from,t.effective_until,
                      t.source_url,t.legal_reference,t.data_status,t.coverage_status,t.source_record_id,
                      t.source_retrieved_at,s.code,s.name,s.data_use_status,s.terms_evidence_url
               FROM impex_tariff_schedule t
               JOIN impex_tariff_source_registry s ON s.id=t.source_registry_id
               WHERE t.jurisdiction_country=%s
                 AND t.effective_from<=%s AND (t.effective_until IS NULL OR t.effective_until>=%s)
                 AND s.is_active=true AND s.data_use_status IN ('public_official','attribution_required')
                 AND """+code_clause+"""
                 AND (t.origin_country IS NULL OR t.origin_country=%s)
               ORDER BY t.tariff_line_code,
                 CASE WHEN t.origin_country=%s THEN 0 ELSE 1 END,
                 t.effective_from DESC,t.source_retrieved_at DESC
               LIMIT %s""",
            [*params,origin,origin,limit])
        rows=cursor.fetchall()
        grouped={}
        for r in rows:
            key=r[0]
            cursor.execute(
                """SELECT component_code,component_name,component_kind,rate_type,ad_valorem_pct,
                          specific_amount,specific_currency,specific_unit,source_notes,calculation_basis
                   FROM impex_tariff_component WHERE tariff_schedule_id=%s
                   ORDER BY component_code""",[key])
            components=[{
                "code":c[0],"name":c[1],"component_kind":c[2],"rate_type":c[3],
                "ad_valorem_pct":str(c[4]) if c[4] is not None else None,
                "specific_amount":str(c[5]) if c[5] is not None else None,
                "specific_currency":c[6].strip() if c[6] else None,
                "specific_unit":c[7],"source_notes":c[8],"calculation_basis":c[9]
            } for c in cursor.fetchall()]
            grouped[key]={
                "id":r[0],"source_version":r[1],"jurisdiction_country":r[2].strip(),
                "origin_country":r[3].strip() if r[3] else None,"hs_code":r[4],
                "tariff_line_code":r[5],"description":r[6],
                "effective_from":r[7].isoformat(),"effective_until":r[8].isoformat() if r[8] else None,
                "source_url":r[9],"legal_reference":r[10],"data_status":r[11],
                "coverage_status":r[12],"source_record_id":r[13],"source_retrieved_at":r[14].isoformat(),
                "source_code":r[15],"source_name":r[16],"source_data_use_status":r[17],
                "terms_evidence_url":r[18],"origin_match":"exact" if r[3] and origin==r[3].strip() else "general",
                "components":components
            }
    # Prefer an origin-specific schedule over the general schedule for each tariff line.
    by_line={}
    for item in grouped.values():
        existing=by_line.get(item["tariff_line_code"])
        if existing is None or (item["origin_match"]=="exact" and existing["origin_match"]!="exact"):
            by_line[item["tariff_line_code"]]=item
    results=sorted(by_line.values(),key=lambda x:x["tariff_line_code"])[:limit]
    return JsonResponse({
        "destination_country":destination,"origin_country":origin,"as_of":as_of.isoformat(),
        "tariff_rates":results,
        "limitations":[
            "Tariff data is returned with its source status and effective dates; a tariff-line match is not a binding customs classification.",
            "Preferential rates require the applicable origin rules and valid proof of origin.",
            "Specific rates require the matching gross/net weight or quantity basis before they can be calculated."
        ]
    })
