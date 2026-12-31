from __future__ import annotations

import csv
import io
import json
import re
import uuid
import unicodedata
from urllib.parse import urlsplit

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body
from .security import audit_event


SUPPLIER_TYPES={"manufacturer","trader","distributor","exporter","service_provider","unknown"}
CANDIDATE_STATUSES={"source_review_required","internal_research","contact_approved","rejected","linked"}
CSV_COLUMNS={
    "company_name","country_code","province","city","supplier_type","website",
    "public_business_email","manufacturer_claimed","employee_count","year_established",
    "certifications","product_categories","hs_codes","profile_summary",
    "source_record_id","source_record_url","evidence_url"
}
EMAIL_RE=re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _domain(url):
    if not isinstance(url,str) or len(url)>2048:
        return None
    try:
        parsed=urlsplit(url.strip())
        if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        host=parsed.hostname.lower().rstrip(".")
        if not host or any(ch.isspace() for ch in host):
            return None
        return host[4:] if host.startswith("www.") else host
    except ValueError:
        return None


def _source_url_allowed(url,allowed_domains,optional=False):
    if not url and optional:
        return True
    host=_domain(url)
    if not host:
        return False
    if isinstance(allowed_domains,str):
        try:
            parsed_domains=json.loads(allowed_domains)
            allowed_domains=parsed_domains if isinstance(parsed_domains,list) else [allowed_domains]
        except (TypeError,ValueError):
            allowed_domains=[allowed_domains]
    for allowed in allowed_domains or []:
        domain=str(allowed).lower().lstrip(".")
        if host==domain or host.endswith("."+domain):
            return True
    return False


def _normalize_name(value):
    # Keep letters and numbers from every script so non-Latin company names
    # remain distinguishable during buyer-private duplicate detection.
    normalized=unicodedata.normalize("NFKC",str(value)).casefold()
    return re.sub(r"[\W_]+"," ",normalized,flags=re.UNICODE).strip()


def _split_values(value,max_items=50,max_length=120):
    if not value:
        return []
    values=[]
    for item in value.split(";"):
        item=item.strip()
        if item and item not in values:
            if len(item)>max_length or len(values)>=max_items:
                raise ValueError("A list field contains too many or too-long values.")
            values.append(item)
    return values


def _candidate_access(context,business_id,candidate_id,write=False):
    needed="procurement.write" if write else "procurement.read"
    if needed not in context["permissions"]:
        return None,False
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT c.id,c.source_registry_id,c.company_name,c.website_domain,c.country_code,
                      c.source_data_status,c.linked_supplier_business_id,s.data_use_status
               FROM impex_supplier_candidate c
               JOIN impex_supplier_source_registry s ON s.id=c.source_registry_id
               WHERE c.id=%s AND c.buyer_business_id=%s""",[candidate_id,business_id])
        row=cursor.fetchone()
    return row,bool(row)


@require_http_methods(["GET"])
def supplier_candidate_sources(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id,code,name,source_type,source_url,country_code,province,city,
                      data_use_status,source_notes,source_snapshot_date,is_active,last_checked_at,
                      terms_evidence_url,terms_reviewed_at,terms_reviewed_by
               FROM impex_supplier_source_registry WHERE is_active=true
               ORDER BY country_code,province,city,name""")
        rows=cursor.fetchall()
    return JsonResponse({"sources":[{
        "id":r[0],"code":r[1],"name":r[2],"source_type":r[3],"source_url":r[4],
        "country_code":r[5].strip() if r[5] else None,"province":r[6],"city":r[7],
        "data_use_status":r[8],"source_notes":r[9],
        "source_snapshot_date":r[10].isoformat() if r[10] else None,
        "is_active":r[11],"last_checked_at":r[12].isoformat() if r[12] else None,
        "terms_evidence_url":r[13],"terms_reviewed_at":r[14].isoformat() if r[14] else None,
        "terms_reviewed_by":r[15]
    } for r in rows]})


@require_http_methods(["GET"])
def supplier_candidate_collection(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    try:
        page=int(request.GET.get("page","1"))
        page_size=int(request.GET.get("page_size","25"))
    except (TypeError,ValueError):
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    if page<1 or not 1<=page_size<=100:
        return JsonResponse({"detail":"page must be positive and page_size must be 1-100."},status=400)
    clauses=["c.buyer_business_id=%s"]
    params=[business_id]
    q=request.GET.get("q","").strip()
    if q:
        if len(q)>120:
            return JsonResponse({"detail":"q must be at most 120 characters."},status=400)
        clauses.append("""(c.company_name ILIKE %s OR COALESCE(c.website,'') ILIKE %s
                          OR COALESCE(c.city,'') ILIKE %s OR COALESCE(c.profile_summary,'') ILIKE %s)""")
        params.extend([f"%{q}%"]*4)
    status=request.GET.get("status","").strip()
    if status:
        if status not in CANDIDATE_STATUSES:
            return JsonResponse({"detail":"Unsupported candidate status."},status=400)
        clauses.append("c.source_data_status=%s");params.append(status)
    source_id=request.GET.get("source_id","").strip()
    if source_id:
        clauses.append("c.source_registry_id=%s");params.append(source_id)
    for key,column,max_length in (
        ("country_code","c.country_code",2),("province","c.province",80),
        ("city","c.city",100),("supplier_type","c.supplier_type",32)):
        value=request.GET.get(key,"").strip()
        if value:
            if len(value)>max_length:
                return JsonResponse({"detail":f"{key} is too long."},status=400)
            if key=="country_code":
                value=value.upper()
                if not re.fullmatch(r"[A-Z]{2}",value):
                    return JsonResponse({"detail":"country_code must be ISO-2."},status=400)
            if key=="supplier_type" and value not in SUPPLIER_TYPES:
                return JsonResponse({"detail":"Unsupported supplier_type."},status=400)
            clauses.append(f"{column}=%s");params.append(value)
    manufacturer=request.GET.get("manufacturer_only","").lower()
    if manufacturer not in {"","true","false"}:
        return JsonResponse({"detail":"manufacturer_only must be true or false."},status=400)
    if manufacturer:
        clauses.append("c.manufacturer_claimed=%s");params.append(manufacturer=="true")
    category=request.GET.get("product_category","").strip()
    if category:
        clauses.append("""EXISTS (SELECT 1 FROM jsonb_array_elements_text(c.product_categories) x(value)
                                  WHERE x.value ILIKE %s)""")
        params.append(f"%{category}%")
    hs_code=request.GET.get("hs_code","").strip()
    if hs_code:
        if not re.fullmatch(r"[0-9]{2,10}",hs_code):
            return JsonResponse({"detail":"hs_code must contain 2-10 digits."},status=400)
        clauses.append("c.hs_codes @> %s::jsonb");params.append(json.dumps([hs_code]))
    where=" AND ".join(clauses)
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM impex_supplier_candidate c WHERE "+where,params)
        total=cursor.fetchone()[0]
        cursor.execute(
            """SELECT c.id,c.company_name,c.website,c.website_domain,c.country_code,c.province,c.city,
                      c.supplier_type,c.product_categories,c.hs_codes,c.public_business_email,
                      c.manufacturer_claimed,c.employee_count,c.year_established,c.certifications,
                      c.profile_summary,c.source_record_url,c.evidence_url,c.source_accessed_at,
                      c.source_data_status,c.review_notes,c.linked_supplier_business_id,
                      s.code,s.name,s.data_use_status,c.created_at,c.updated_at
               FROM impex_supplier_candidate c
               JOIN impex_supplier_source_registry s ON s.id=c.source_registry_id
               WHERE """+where+" ORDER BY CASE WHEN c.country_code='PK' AND lower(COALESCE(c.province,''))='punjab' THEN 0 ELSE 1 END,c.created_at DESC,c.id LIMIT %s OFFSET %s",
            [*params,page_size,(page-1)*page_size])
        rows=cursor.fetchall()
    return JsonResponse({
        "candidates":[{
            "id":r[0],"company_name":r[1],"website":r[2],"website_domain":r[3],
            "country_code":r[4].strip(),"province":r[5],"city":r[6],"supplier_type":r[7],
            "product_categories":r[8],"hs_codes":r[9],"public_business_email":r[10],
            "manufacturer_claimed":r[11],"employee_count":r[12],"year_established":r[13],
            "certifications":r[14],"profile_summary":r[15],"source_record_url":r[16],
            "evidence_url":r[17],"source_accessed_at":r[18].isoformat(),
            "status":r[19],"review_notes":r[20],"linked_supplier_business_id":r[21],
            "source_code":r[22],"source_name":r[23],"source_data_use_status":r[24],
            "created_at":r[25].isoformat(),"updated_at":r[26].isoformat()
        } for r in rows],
        "pagination":{"page":page,"page_size":page_size,"total":total}
    })


@require_http_methods(["POST"])
def import_supplier_candidates(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.write")
    if error:
        return error
    upload=request.FILES.get("file")
    source_code=request.POST.get("source_code","").strip()
    if not upload:
        return JsonResponse({"detail":"Upload a CSV file in the file field."},status=400)
    if upload.size>5*1024*1024:
        return JsonResponse({"detail":"CSV files are limited to 5 MB."},status=413)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id,code,allowed_domains,data_use_status,is_active
               FROM impex_supplier_source_registry WHERE code=%s""",[source_code])
        source=cursor.fetchone()
    if not source or not source[4] or source[3]=="restricted":
        return JsonResponse({"detail":"The selected supplier source is unavailable for import."},status=409)
    try:
        decoded=upload.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return JsonResponse({"detail":"CSV must use UTF-8 encoding."},status=400)
    reader=csv.DictReader(io.StringIO(decoded))
    headers=set(reader.fieldnames or [])
    required={"company_name","country_code","source_record_url"}
    if not required.issubset(headers) or not headers.issubset(CSV_COLUMNS):
        return JsonResponse({
            "detail":"CSV headers must include company_name, country_code and source_record_url and may contain only supported business fields.",
            "required_headers":sorted(required),"allowed_headers":sorted(CSV_COLUMNS)
        },status=400)
    csv_rows=list(reader)
    if len(csv_rows)>5000:
        return JsonResponse({"detail":"CSV is limited to 5000 data rows."},status=413)
    accepted=0
    duplicates=0
    rejected=0
    errors=[]
    initial_status="source_review_required" if source[3]=="not_reviewed" else "internal_research"
    with transaction.atomic():
        for row_number,row in enumerate(csv_rows,start=2):
            try:
                name=(row.get("company_name") or "").strip()
                country=(row.get("country_code") or "").strip().upper()
                if not name or len(name)>200:
                    raise ValueError("company_name is required and must be at most 200 characters.")
                if not re.fullmatch(r"[A-Z]{2}",country):
                    raise ValueError("country_code must be ISO-2.")
                website=(row.get("website") or "").strip() or None
                domain=_domain(website) if website else None
                if website and not domain:
                    raise ValueError("website must be a valid HTTP or HTTPS URL.")
                source_url=(row.get("source_record_url") or "").strip()
                if len(source_url)>2048:
                    raise ValueError("source_record_url is too long.")
                manual_source=source[1]=="manual_business_submission"
                if manual_source:
                    if source_url and not _domain(source_url):
                        raise ValueError("source_record_url must be a valid HTTP or HTTPS URL.")
                    source_url=source_url or website or (row.get("evidence_url") or "").strip()
                elif not _source_url_allowed(source_url,source[2]):
                    raise ValueError("source_record_url must belong to the selected source's approved domain.")
                evidence=(row.get("evidence_url") or "").strip() or source_url
                if len(evidence)>2048:
                    raise ValueError("evidence_url is too long.")
                if manual_source:
                    if not _domain(evidence):
                        raise ValueError("A valid evidence_url is required for manual submissions.")
                elif not (_source_url_allowed(evidence,source[2]) or (domain and _domain(evidence)==domain)):
                    raise ValueError("evidence_url must be on the source domain or the candidate's official website.")
                if not evidence:
                    raise ValueError("evidence_url is required.")
                email=(row.get("public_business_email") or "").strip().lower() or None
                if email and (len(email)>254 or not EMAIL_RE.fullmatch(email)):
                    raise ValueError("public_business_email is not a valid email address.")
                supplier_type=(row.get("supplier_type") or "unknown").strip().lower()
                if supplier_type not in SUPPLIER_TYPES:
                    raise ValueError("supplier_type is not supported.")
                manufacturer_text=(row.get("manufacturer_claimed") or "").strip().lower()
                if manufacturer_text not in {"","true","false","yes","no","1","0"}:
                    raise ValueError("manufacturer_claimed must be true or false.")
                manufacturer=manufacturer_text in {"true","yes","1"}
                def optional_int(field,minimum,maximum):
                    value=(row.get(field) or "").strip()
                    if not value:
                        return None
                    number=int(value)
                    if not minimum<=number<=maximum:
                        raise ValueError(f"{field} is outside its allowed range.")
                    return number
                employees=optional_int("employee_count",1,1000000)
                established=optional_int("year_established",1800,2100)
                hs_codes=_split_values(row.get("hs_codes",""),max_items=50,max_length=10)
                if any(not re.fullmatch(r"[0-9]{2,10}",value) for value in hs_codes):
                    raise ValueError("hs_codes must contain 2-10 digit numeric codes.")
                categories=_split_values(row.get("product_categories",""),max_items=50,max_length=120)
                certifications=_split_values(row.get("certifications",""),max_items=50,max_length=120)
                province=(row.get("province") or "").strip() or None
                city=(row.get("city") or "").strip() or None
                summary=(row.get("profile_summary") or "").strip() or None
                if province and len(province)>80 or city and len(city)>100 or summary and len(summary)>2000:
                    raise ValueError("province, city or profile_summary exceeds its allowed length.")
                source_record_id=(row.get("source_record_id") or "").strip() or None
                if source_record_id and len(source_record_id)>200:
                    raise ValueError("source_record_id must be at most 200 characters.")
                normalized=_normalize_name(name)
                with connection.cursor() as cursor:
                    cursor.execute(
                        """SELECT id FROM impex_supplier_candidate
                           WHERE buyer_business_id=%s AND (
                             (source_record_id IS NOT NULL AND source_registry_id=%s AND source_record_id=%s)
                             OR (%s IS NOT NULL AND website_domain=%s AND normalized_company_name=%s)
                             OR (%s IS NULL AND normalized_company_name=%s))
                           LIMIT 1""",[business_id,source[0],source_record_id,domain,domain,normalized,domain,normalized])
                    if cursor.fetchone():
                        duplicates+=1
                        continue
                    candidate_id=str(uuid.uuid4())
                    cursor.execute(
                        """INSERT INTO impex_supplier_candidate
                           (id,buyer_business_id,source_registry_id,source_record_id,company_name,
                            normalized_company_name,website,website_domain,country_code,province,city,
                            supplier_type,product_categories,hs_codes,public_business_email,
                            manufacturer_claimed,employee_count,year_established,certifications,
                            profile_summary,source_record_url,evidence_url,source_data_status,created_by_user_id)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,
                                   %s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s)
                           ON CONFLICT DO NOTHING RETURNING id""",
                        [candidate_id,business_id,source[0],source_record_id,name,normalized,website,domain,
                         country,province,city,supplier_type,json.dumps(categories),json.dumps(hs_codes),
                         email,manufacturer,employees,established,json.dumps(certifications),summary,
                         source_url,evidence,initial_status,context["actor"]["id"]])
                    if not cursor.fetchone():
                        duplicates+=1
                        continue
                    cursor.execute(
                        """INSERT INTO impex_supplier_candidate_event
                           (id,candidate_id,actor_business_id,actor_user_id,action,to_status,notes,metadata)
                           VALUES (%s,%s,%s,%s,'candidate_imported',%s,%s,%s::jsonb)""",
                        [str(uuid.uuid4()),candidate_id,business_id,context["actor"]["id"],
                         initial_status,"Imported from "+source[1],json.dumps({"source_code":source[1],"row":row_number})])
                accepted+=1
            except (ValueError,TypeError) as exc:
                rejected+=1
                if len(errors)<50:
                    errors.append({"row":row_number,"error":str(exc)})
    audit_event(context["actor"]["id"],"supplier_candidates.imported","supplier_candidate_import",source[1],request)
    return JsonResponse({
        "source_code":source[1],"accepted":accepted,"duplicates":duplicates,"rejected":rejected,
        "initial_status":initial_status,"errors":errors
    },status=201)


@require_http_methods(["POST"])
def review_supplier_candidate(request,business_id,candidate_id):
    context,error=authorize_request(request,business_id,"procurement.write")
    if error:
        return error
    data,error=_json_body(request,8192)
    if error:
        return error
    if not isinstance(data,dict) or set(data)-{"status","notes"}:
        return JsonResponse({"detail":"Only status and notes are accepted."},status=400)
    target=data.get("status")
    notes=data.get("notes")
    if not isinstance(target,str) or target not in {"internal_research","contact_approved","rejected"}:
        return JsonResponse({"detail":"Unsupported candidate review status."},status=400)
    if notes is not None and (not isinstance(notes,str) or len(notes)>2000):
        return JsonResponse({"detail":"notes must be at most 2000 characters."},status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT c.source_data_status,s.data_use_status,s.is_active FROM impex_supplier_candidate c
                   JOIN impex_supplier_source_registry s ON s.id=c.source_registry_id
                   WHERE c.id=%s AND c.buyer_business_id=%s FOR UPDATE OF c""",
                [candidate_id,business_id])
            row=cursor.fetchone()
            if not row:
                return JsonResponse({"detail":"Supplier candidate not found."},status=404)
            old_status,source_use,source_active=row
            if (not source_active or source_use=="restricted") and target!="rejected":
                return JsonResponse({"detail":"The source is inactive or restricted; this candidate can only be rejected."},status=409)
            if old_status in {"rejected","linked"}:
                return JsonResponse({"detail":"This candidate is in a terminal state."},status=409)
            if target=="contact_approved" and source_use not in {"contact_permitted","redistribution_authorized"}:
                return JsonResponse({"detail":"The source's data-use permissions have not been reviewed for contact. Keep this candidate in internal research until the source registry is cleared."},status=409)
            cursor.execute(
                """UPDATE impex_supplier_candidate SET source_data_status=%s,review_notes=%s,updated_at=now()
                   WHERE id=%s""",[target,notes,candidate_id])
            cursor.execute(
                """INSERT INTO impex_supplier_candidate_event
                   (id,candidate_id,actor_business_id,actor_user_id,action,from_status,to_status,notes)
                   VALUES (%s,%s,%s,%s,'candidate_reviewed',%s,%s,%s)""",
                [str(uuid.uuid4()),candidate_id,business_id,context["actor"]["id"],old_status,target,notes])
    audit_event(context["actor"]["id"],"supplier_candidate.reviewed","supplier_candidate",candidate_id,request)
    return JsonResponse({"candidate_id":candidate_id,"status":target})


@require_http_methods(["POST"])
def link_supplier_candidate(request,business_id,candidate_id):
    context,error=authorize_request(request,business_id,"procurement.write")
    if error:
        return error
    data,error=_json_body(request,8192)
    if error:
        return error
    if not isinstance(data,dict) or set(data)!={"supplier_business_id"}:
        return JsonResponse({"detail":"Only supplier_business_id is accepted."},status=400)
    supplier_business_id=data.get("supplier_business_id")
    if not isinstance(supplier_business_id,str) or not supplier_business_id.strip():
        return JsonResponse({"detail":"supplier_business_id is required."},status=400)
    supplier_business_id=supplier_business_id.strip()
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT c.source_data_status,c.website_domain,s.data_use_status,s.is_active
                   FROM impex_supplier_candidate c
                   JOIN impex_supplier_source_registry s ON s.id=c.source_registry_id
                   WHERE c.id=%s AND c.buyer_business_id=%s FOR UPDATE OF c""",[candidate_id,business_id])
            candidate=cursor.fetchone()
            if not candidate:
                return JsonResponse({"detail":"Supplier candidate not found."},status=404)
            if candidate[0] not in {"internal_research","contact_approved"}:
                return JsonResponse({"detail":"Only reviewed candidates can be linked."},status=409)
            if not candidate[3] or candidate[2]=="restricted":
                return JsonResponse({"detail":"The source is inactive or restricted; this candidate cannot be linked."},status=409)
            if not candidate[1]:
                return JsonResponse({"detail":"A candidate website is required for identity matching."},status=409)
            cursor.execute(
                """SELECT b.status,b.verification_status,s.publication_status,s.website,r.status
                   FROM impex_buyer_business b
                   JOIN impex_supplier_profile s ON s.business_id=b.id
                   JOIN impex_business_trade_role r ON r.business_id=b.id AND r.role='supplier'
                   WHERE b.id=%s""",[supplier_business_id])
            supplier=cursor.fetchone()
            if not supplier or supplier[0]!="active" or supplier[1]!="approved" or supplier[2]!="published" or supplier[4]!="active":
                return JsonResponse({"detail":"The linked supplier must be active, company-verified and publicly published."},status=409)
            supplier_domain=_domain(supplier[3])
            if not supplier_domain or supplier_domain!=candidate[1]:
                return JsonResponse({"detail":"Candidate and verified supplier website domains do not match."},status=409)
            cursor.execute(
                """UPDATE impex_supplier_candidate SET linked_supplier_business_id=%s,
                   source_data_status='linked',updated_at=now() WHERE id=%s""",
                [supplier_business_id,candidate_id])
            cursor.execute(
                """INSERT INTO impex_supplier_candidate_event
                   (id,candidate_id,actor_business_id,actor_user_id,action,from_status,to_status,metadata)
                   VALUES (%s,%s,%s,%s,'candidate_linked',%s,'linked',%s::jsonb)""",
                [str(uuid.uuid4()),candidate_id,business_id,context["actor"]["id"],candidate[0],
                 json.dumps({"supplier_business_id":supplier_business_id})])
    audit_event(context["actor"]["id"],"supplier_candidate.linked","supplier_candidate",candidate_id,request)
    return JsonResponse({"candidate_id":candidate_id,"supplier_business_id":supplier_business_id,"status":"linked"})
