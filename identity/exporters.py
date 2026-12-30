from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

from django.db import connection, transaction
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _json_value
from .company_verification import MAX_DOCUMENT_BYTES, _private_storage

TRADE_TERMS = {"EXW","FCA","CPT","CIP","DAP","DPU","DDP","FAS","FOB","CFR","CIF"}
CREDENTIAL_TYPES = {"export_license","trade_registration","certificate","quality_certification","other"}


def _country_list(value, field):
    if not isinstance(value, list) or len(value) > 100:
        return None, f"{field} must be a list of at most 100 ISO country codes."
    result = []
    for country in value:
        if not isinstance(country, str) or len(country.strip()) != 2 or not country.strip().isascii() or not country.strip().isalpha():
            return None, f"{field} entries must be two-letter ISO country codes."
        code = country.strip().upper()
        if code not in result:
            result.append(code)
    return result, None


def _trade_terms(value):
    if not isinstance(value, list) or len(value) > len(TRADE_TERMS):
        return None, "preferred_trade_terms must be a list of supported Incoterms 2020 codes."
    result = []
    for term in value:
        if not isinstance(term, str) or term.strip().upper() not in TRADE_TERMS:
            return None, "Trade terms must use Incoterms 2020 codes."
        code = term.strip().upper()
        if code not in result:
            result.append(code)
    return result, None


def _capacity(value, business_id):
    if not isinstance(value, list) or len(value) > 100:
        return None, "export_capacity must be a list of at most 100 product capacity records."
    normalized = []
    product_ids = []
    for item in value:
        if not isinstance(item, dict) or set(item) - {"product_id","annual_quantity","unit","notes"}:
            return None, "Each capacity record supports product_id, annual_quantity, unit and notes only."
        product_id = item.get("product_id")
        quantity = item.get("annual_quantity")
        unit = item.get("unit")
        notes = item.get("notes")
        if not isinstance(product_id, str) or not product_id.strip():
            return None, "Each capacity record requires a product_id."
        try:
            amount = Decimal(str(quantity))
        except (InvalidOperation, TypeError, ValueError):
            return None, "annual_quantity must be a positive decimal."
        if not amount.is_finite() or amount <= 0 or amount > Decimal("999999999999.999999"):
            return None, "annual_quantity must be greater than zero and fit the supported numeric range."
        if not isinstance(unit, str) or not unit.strip() or len(unit.strip()) > 40:
            return None, "Each capacity record requires a unit of at most 40 characters."
        if notes is not None and (not isinstance(notes, str) or len(notes) > 500):
            return None, "Capacity notes must be at most 500 characters."
        normalized.append({"product_id":product_id.strip(),"annual_quantity":str(amount),
                           "unit":unit.strip(),"notes":notes.strip() if notes else None})
        product_ids.append(product_id.strip())
    if product_ids:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_product WHERE is_active AND id = ANY(%s)", [product_ids])
            found = {row[0] for row in cursor.fetchall()}
        if found != set(product_ids):
            return None, "Every capacity product_id must reference an active catalog product."
    return normalized, None


@require_http_methods(["GET","PUT"])
def exporter_profile(request, business_id):
    context, error = authorize_request(request,business_id,"business.read" if request.method=="GET" else "supplier.manage")
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT s.public_name,s.supplier_type,s.publication_status,s.export_markets,
                      s.annual_export_volume_band,s.export_capacity,s.preferred_trade_terms,
                      s.export_readiness_status,b.verification_status
               FROM impex_supplier_profile s
               JOIN impex_buyer_business b ON b.id=s.business_id
               WHERE s.business_id=%s""",[business_id],
        )
        row=cursor.fetchone()
    if request.method=="GET":
        if not row or row[1]!="exporter":
            return JsonResponse({"detail":"Exporter profile not found."},status=404)
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id,credential_type,name,credential_number,issuing_authority,
                          issuing_country,valid_from,valid_until,evidence_url,
                          verification_status,verification_note,created_at,updated_at
                   FROM impex_exporter_credential WHERE business_id=%s AND deleted_at IS NULL
                   ORDER BY credential_type,name,id""",[business_id],
            )
            credentials=cursor.fetchall()
        return JsonResponse({"exporter":{
            "business_id":business_id,"public_name":row[0],"publication_status":row[2],
            "company_verification_status":row[8],"export_markets":_json_value(row[3]),
            "annual_export_volume_band":row[4],"export_capacity":_json_value(row[5]),
            "preferred_trade_terms":_json_value(row[6]),"readiness_status":row[7],
            "credentials":[{"id":c[0],"credential_type":c[1],"name":c[2],
                "credential_number":c[3],"issuing_authority":c[4],"issuing_country":c[5],
                "valid_from":c[6].isoformat() if c[6] else None,
                "valid_until":c[7].isoformat() if c[7] else None,"evidence_url":c[8],
                "verification_status":c[9],"verification_note":c[10],
                "created_at":c[11].isoformat(),"updated_at":c[12].isoformat()} for c in credentials]
        }})
    data,error=_json_body(request)
    if error:
        return error
    allowed={"export_markets","annual_export_volume_band","export_capacity","preferred_trade_terms"}
    if not data or set(data)-allowed:
        return JsonResponse({"detail":"Only export_markets, annual_export_volume_band, export_capacity and preferred_trade_terms are supported."},status=400)
    if row and row[1]!="exporter":
        return JsonResponse({"detail":"Set supplier_type='exporter' on the Supplier profile before configuring exports."},status=409)
    if not row:
        return JsonResponse({"detail":"Create the Supplier profile and classify it as exporter first."},status=409)
    values={}
    if "export_markets" in data:
        values["export_markets"],err=_country_list(data["export_markets"],"export_markets")
        if err: return JsonResponse({"detail":err},status=400)
    if "annual_export_volume_band" in data:
        band=data["annual_export_volume_band"]
        if band is not None and (not isinstance(band,str) or len(band)>80):
            return JsonResponse({"detail":"annual_export_volume_band must be at most 80 characters or null."},status=400)
        values["annual_export_volume_band"]=band.strip() if isinstance(band,str) and band.strip() else None
    if "export_capacity" in data:
        values["export_capacity"],err=_capacity(data["export_capacity"],business_id)
        if err: return JsonResponse({"detail":err},status=400)
    if "preferred_trade_terms" in data:
        values["preferred_trade_terms"],err=_trade_terms(data["preferred_trade_terms"])
        if err: return JsonResponse({"detail":err},status=400)
    if not values:
        return JsonResponse({"detail":"No supported exporter configuration fields supplied."},status=400)
    assignments=", ".join(f"{field}=%s::jsonb" if field in {"export_markets","export_capacity","preferred_trade_terms"} else f"{field}=%s" for field in values)
    params=[json.dumps(v) if k in {"export_markets","export_capacity","preferred_trade_terms"} else v for k,v in values.items()]
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT export_markets,export_capacity,preferred_trade_terms FROM impex_supplier_profile WHERE business_id=%s FOR UPDATE",[business_id])
            current=cursor.fetchone()
            merged={
                "export_markets":values.get("export_markets",_json_value(current[0])),
                "export_capacity":values.get("export_capacity",_json_value(current[1])),
                "preferred_trade_terms":values.get("preferred_trade_terms",_json_value(current[2])),
            }
            readiness="ready" if all(merged[k] for k in merged) else "in_progress" if any(merged[k] for k in merged) else "not_configured"
            cursor.execute(f"UPDATE impex_supplier_profile SET {assignments},export_readiness_status=%s,updated_at=now() WHERE business_id=%s",
                           [*params,readiness,business_id])
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'business.exporter_configuration_updated','supplier_profile',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,business_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"updated_fields":sorted(values),"readiness_status":readiness})],
            )
    return JsonResponse({"detail":"Exporter configuration saved.","readiness_status":readiness,
                          "updated_fields":sorted(values)})


@require_http_methods(["POST","DELETE"])
def exporter_credential(request,business_id,credential_id=None):
    context,error=authorize_request(request,business_id,"supplier.manage")
    if error: return error
    if request.method=="POST":
        data,error=_json_body(request,8192)
        if error: return error
        allowed={"credential_type","name","credential_number","issuing_authority","issuing_country","valid_from","valid_until","evidence_url"}
        if set(data)-allowed: return JsonResponse({"detail":"Unsupported credential fields supplied."},status=400)
        ctype=data.get("credential_type"); name=data.get("name"); country=data.get("issuing_country")
        if ctype not in CREDENTIAL_TYPES: return JsonResponse({"detail":"Invalid credential_type."},status=400)
        if not isinstance(name,str) or not name.strip() or len(name.strip())>160: return JsonResponse({"detail":"Credential name is required (max 160 characters)."},status=400)
        if not isinstance(country,str) or len(country.strip())!=2 or not country.strip().isascii() or not country.strip().isalpha(): return JsonResponse({"detail":"issuing_country must be a two-letter ISO country code."},status=400)
        def optional_text(field,limit):
            value=data.get(field)
            if value is not None and (not isinstance(value,str) or len(value.strip())>limit): raise ValueError(field)
            return value.strip() if isinstance(value,str) and value.strip() else None
        try:
            number=optional_text("credential_number",120)
            authority=optional_text("issuing_authority",160)
            evidence=optional_text("evidence_url",1000)
        except ValueError as exc: return JsonResponse({"detail":f"{exc.args[0]} has an invalid length."},status=400)
        if evidence:
            parsed=urlparse(evidence)
            if parsed.scheme!="https" or not parsed.netloc or parsed.username or parsed.password:
                return JsonResponse({"detail":"evidence_url must be a valid HTTPS URL."},status=400)
        try:
            start=date.fromisoformat(data["valid_from"]) if data.get("valid_from") else None
            end=date.fromisoformat(data["valid_until"]) if data.get("valid_until") else None
        except (TypeError,ValueError): return JsonResponse({"detail":"Credential dates must use YYYY-MM-DD."},status=400)
        if start and end and end<start: return JsonResponse({"detail":"valid_until cannot be earlier than valid_from."},status=400)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM impex_supplier_profile WHERE business_id=%s AND supplier_type='exporter'",[business_id])
                if not cursor.fetchone(): return JsonResponse({"detail":"Configure an Exporter profile first."},status=409)
                cid=str(uuid.uuid4())
                cursor.execute(
                    """INSERT INTO impex_exporter_credential
                       (id,business_id,credential_type,name,credential_number,issuing_authority,
                        issuing_country,valid_from,valid_until,evidence_url)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    [cid,business_id,ctype,name.strip(),number,authority,country.upper(),start,end,evidence],
                )
                cursor.execute(
                    """INSERT INTO impex_audit_event
                       (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                       VALUES (%s,%s,%s,'business.exporter_credential_declared','exporter_credential',%s,%s,%s::jsonb)""",
                    [str(uuid.uuid4()),context["actor"]["id"],business_id,cid,request.META.get("REMOTE_ADDR"),
                     json.dumps({"credential_type":ctype,"issuing_country":country.upper()})],
                )
        return JsonResponse({"credential_id":cid,"verification_status":"declared"},status=201)
    if request.method=="DELETE":
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("UPDATE impex_exporter_credential SET deleted_at=now(),updated_at=now() WHERE id=%s AND business_id=%s AND deleted_at IS NULL RETURNING id",[credential_id,business_id])
                deleted=cursor.fetchone()
                if not deleted: return JsonResponse({"detail":"Credential not found."},status=404)
                cursor.execute(
                    """INSERT INTO impex_audit_event
                       (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                       VALUES (%s,%s,%s,'business.exporter_credential_deactivated','exporter_credential',%s,%s,'{}'::jsonb)""",
                    [str(uuid.uuid4()),context["actor"]["id"],business_id,credential_id,request.META.get("REMOTE_ADDR")],
                )
        return JsonResponse({"detail":"Credential deactivated."})


@require_http_methods(["GET"])
def public_exporter_search(request):
    try:
        page=max(1,int(request.GET.get("page","1")))
        size=min(100,max(1,int(request.GET.get("page_size","20"))))
    except (TypeError,ValueError):
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    clauses=["b.status='active'","b.deleted_at IS NULL","b.verification_status='approved'",
             "s.publication_status='published'","s.supplier_type='exporter'",
             "s.export_readiness_status='ready'"]
    params=[]
    market=request.GET.get("market","").strip()
    if market:
        if len(market)!=2 or not market.isascii() or not market.isalpha():
            return JsonResponse({"detail":"market must be a two-letter ISO country code."},status=400)
        clauses.append("s.export_markets @> %s::jsonb")
        params.append(json.dumps([market.upper()]))
    country=request.GET.get("country","").strip()
    if country:
        if len(country)!=2 or not country.isascii() or not country.isalpha():
            return JsonResponse({"detail":"country must be a two-letter ISO country code."},status=400)
        clauses.append("s.country_code=%s")
        params.append(country.upper())
    query=request.GET.get("q","").strip()
    if query:
        clauses.append("(COALESCE(s.public_name,b.name) ILIKE %s OR s.description ILIKE %s OR s.city ILIKE %s)")
        params.extend([f"%{query}%"]*3)
    where=" AND ".join(clauses)
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM impex_supplier_profile s JOIN impex_buyer_business b ON b.id=s.business_id WHERE "+where,params)
        total=cursor.fetchone()[0]
        cursor.execute(
            """SELECT b.id,COALESCE(s.public_name,b.name),b.country_code,s.description,
                      s.city,s.website,s.export_markets,s.annual_export_volume_band
               FROM impex_supplier_profile s JOIN impex_buyer_business b ON b.id=s.business_id
               WHERE """+where+""" ORDER BY COALESCE(s.public_name,b.name),b.id
               LIMIT %s OFFSET %s""",[ *params,size,(page-1)*size],
        )
        rows=cursor.fetchall()
    return JsonResponse({"exporters":[
        {"business_id":r[0],"name":r[1],"country_code":r[2],"description":r[3],
         "city":r[4],"website":r[5],"export_markets":_json_value(r[6]),
         "annual_export_volume_band":r[7]} for r in rows
    ],"pagination":{"page":page,"page_size":size,"total":total}})


@require_http_methods(["GET","POST"])
def exporter_credential_evidence(request,business_id,credential_id):
    context,error=authorize_request(request,business_id,"supplier.manage")
    if error: return error
    if request.method=="GET":
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT evidence_storage_key,evidence_filename,evidence_content_type
                   FROM impex_exporter_credential
                   WHERE id=%s AND business_id=%s AND deleted_at IS NULL""",
                [credential_id,business_id],
            )
            row=cursor.fetchone()
        if not row: return JsonResponse({"detail":"Exporter credential not found."},status=404)
        if not row[0]: return JsonResponse({"detail":"No private evidence file is attached."},status=404)
        try:
            file_obj=_private_storage().open(row[0],"rb")
        except (OSError,RuntimeError):
            return JsonResponse({"detail":"Private evidence storage is unavailable."},status=503)
        safe_name="".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in row[1])[:255]
        response=FileResponse(file_obj,content_type=row[2])
        response["Content-Disposition"]=f'attachment; filename="{safe_name}"'
        response["X-Content-Type-Options"]="nosniff"
        response["Cache-Control"]="private, no-store"
        return response
    uploaded=request.FILES.get("file")
    if not uploaded or uploaded.size<=0 or uploaded.size>MAX_DOCUMENT_BYTES:
        return JsonResponse({"detail":"Attach a PDF, JPEG or PNG file between 1 byte and 10 MB."},status=400)
    original_name=Path((uploaded.name or "evidence").replace("\\\\","/")).name[:255]
    original_name="".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in original_name)[:255]
    head=uploaded.read(16); uploaded.seek(0)
    signatures={"application/pdf":head.startswith(b"%PDF-"),
                "image/jpeg":head.startswith(b"\xff\xd8\xff"),
                "image/png":head.startswith(b"\x89PNG\r\n\x1a\n")}
    content_type=next((mime for mime,valid in signatures.items() if valid),None)
    if not content_type: return JsonResponse({"detail":"Only valid PDF, JPEG and PNG evidence files are accepted."},status=400)
    digest=hashlib.sha256()
    for chunk in uploaded.chunks(): digest.update(chunk)
    uploaded.seek(0)
    try:
        storage=_private_storage()
        storage_key=storage.save(f"exporter-credentials/{business_id}/{credential_id}/{uuid.uuid4().hex}",uploaded)
    except (OSError,RuntimeError):
        return JsonResponse({"detail":"Private evidence storage is unavailable."},status=503)
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE impex_exporter_credential
                       SET evidence_storage_key=%s,evidence_filename=%s,evidence_content_type=%s,
                           evidence_byte_size=%s,evidence_sha256=%s,updated_at=now()
                       WHERE id=%s AND business_id=%s AND deleted_at IS NULL
                         AND evidence_storage_key IS NULL RETURNING id""",
                    [storage_key,original_name,content_type,uploaded.size,digest.hexdigest(),
                     credential_id,business_id],
                )
                if not cursor.fetchone():
                    raise ValueError("Credential missing or evidence already attached.")
                cursor.execute(
                    """INSERT INTO impex_audit_event
                       (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                       VALUES (%s,%s,%s,'business.exporter_evidence_uploaded','exporter_credential',%s,%s,%s::jsonb)""",
                    [str(uuid.uuid4()),context["actor"]["id"],business_id,credential_id,
                     request.META.get("REMOTE_ADDR"),json.dumps({"filename":original_name,
                     "content_type":content_type,"size_bytes":uploaded.size,"sha256":digest.hexdigest()})],
                )
    except ValueError as exc:
        storage.delete(storage_key)
        return JsonResponse({"detail":str(exc)},status=409)
    except Exception:
        storage.delete(storage_key)
        raise
    return JsonResponse({"detail":"Private credential evidence uploaded.","filename":original_name,
                         "content_type":content_type,"size_bytes":uploaded.size},status=201)
