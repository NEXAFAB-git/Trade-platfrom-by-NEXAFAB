from __future__ import annotations

import json
import uuid

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page


QUALIFICATION_STATUSES = {"shortlisted", "contacted", "qualified", "rejected", "archived"}


def _json_value(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return default
    return value


def _requirement(business_id, requirement_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id,product_id,hs_code_id,product_name,origin_countries,
                      destination_country,required_certifications,status
               FROM impex_importer_sourcing_requirement
               WHERE id=%s AND importer_business_id=%s""",
            [requirement_id, business_id],
        )
        return cursor.fetchone()


def _supplier_candidates(requirement):
    query = """
        SELECT b.id,b.name,b.country_code,s.public_name,s.description,s.supplier_type,
               s.city,s.website,s.capabilities,s.certifications,s.export_markets,
               l.id,l.product_id,p.name,p.hs_code_id,l.origin_country,l.lead_time_days,
               op.currency,op.unit_price,op.unit,op.min_quantity
        FROM impex_supplier_profile s
        JOIN impex_buyer_business b ON b.id=s.business_id
        LEFT JOIN impex_supplier_listing l
          ON l.supplier_business_id=b.id
         AND l.publication_status='published'
         AND l.status NOT IN ('suspended','removed','inactive')
        LEFT JOIN impex_product p ON p.id=l.product_id AND p.is_active=true
        LEFT JOIN LATERAL (
          SELECT o.currency,o.unit_price,o.unit,o.min_quantity
          FROM impex_offer_price o
          WHERE o.supplier_listing_id=l.id
            AND o.source_status IN ('declared','verified')
            AND (o.valid_from IS NULL OR o.valid_from<=CURRENT_DATE)
            AND (o.valid_until IS NULL OR o.valid_until>=CURRENT_DATE)
          ORDER BY o.created_at DESC,o.id DESC LIMIT 1
        ) op ON true
        WHERE b.status='active' AND b.deleted_at IS NULL
          AND b.verification_status='approved'
          AND s.publication_status='published'
          AND (s.supplier_type<>'exporter' OR s.export_readiness_status='ready')
        ORDER BY b.id,l.id
        LIMIT 5000
    """
    with connection.cursor() as cursor:
        cursor.execute(query)
        rows = cursor.fetchall()

    product_id, hs_code_id, product_name = requirement[1], requirement[2], requirement[3]
    origins = [str(x).upper() for x in _json_value(requirement[4], [])]
    destination = (requirement[5] or "").strip().upper()
    required_certs = [str(x).strip().casefold() for x in _json_value(requirement[6], [])]
    grouped = {}

    for row in rows:
        (business_id,name,country,public_name,description,supplier_type,city,website,
         capabilities,certifications,markets,listing_id,listing_product_id,listing_name,
         listing_hs_id,origin,lead_time,currency,price,unit,minimum) = row
        capability_values = _json_value(capabilities, [])
        cert_values = _json_value(certifications, [])
        market_values = [str(x).upper() for x in _json_value(markets, [])]
        capability_text = " ".join(str(x) for x in capability_values).casefold()
        product_text = (listing_name or "").casefold()
        requested_text = product_name.casefold()
        reasons = []
        gaps = []

        if product_id and listing_product_id == product_id:
            product_score = 60
            reasons.append("Exact catalog product match")
        elif hs_code_id and listing_hs_id == hs_code_id:
            product_score = 50
            reasons.append("Exact HS-code match")
        elif requested_text in product_text or requested_text in capability_text:
            product_score = 30
            reasons.append("Product name or declared capability match")
        else:
            continue

        if origins:
            declared_origins = {str(origin or "").upper(), str(country or "").upper()}
            if not declared_origins.intersection(origins):
                continue
            origin_score = 15
            reasons.append("Declared origin matches requested origin")
        else:
            origin_score = 10

        if supplier_type == "exporter":
            if destination not in market_values:
                continue
            destination_score = 10
            reasons.append("Exporter declares the requested destination market")
        else:
            destination_score = 5

        normalized_certs = {str(x).strip().casefold() for x in cert_values}
        matched_certs = [x for x in required_certs if x in normalized_certs]
        if required_certs:
            if len(matched_certs) == len(required_certs):
                cert_score = 10
                reasons.append("All required certifications are declared")
            elif matched_certs:
                cert_score = 5
                gaps.extend([x for x in required_certs if x not in normalized_certs])
                reasons.append("Some required certifications are declared")
            else:
                cert_score = 0
                gaps.extend(required_certs)
        else:
            cert_score = 10

        score = min(100, product_score + origin_score + destination_score + cert_score)
        listing = None
        if listing_id:
            listing = {
                "id": listing_id, "product_id": listing_product_id,
                "product_name": listing_name, "hs_code_id": listing_hs_id,
                "origin_country": origin, "lead_time_days": lead_time,
                "offer_price": ({
                    "currency": currency.strip(), "unit_price": str(price),
                    "unit": unit, "minimum_quantity": str(minimum),
                } if currency else None),
            }
        candidate = {
            "business_id": business_id,
            "name": public_name or name,
            "country_code": country.strip() if country else None,
            "supplier_type": supplier_type,
            "description": description,
            "city": city,
            "website": website,
            "match_score": score,
            "match_reasons": reasons,
            "qualification_gaps": gaps,
            "certification_evidence_status": "supplier-declared; not independently verified",
            "listing": listing,
        }
        previous = grouped.get(business_id)
        if previous is None or score > previous["match_score"]:
            grouped[business_id] = candidate

    return sorted(grouped.values(), key=lambda x: (-x["match_score"], x["name"].casefold(), x["business_id"]))


@require_http_methods(["GET"])
def sourcing_requirement_matches(request, business_id, requirement_id):
    context, error = authorize_request(request, business_id, "procurement.read")
    if error:
        return error
    requirement = _requirement(business_id, requirement_id)
    if not requirement:
        return JsonResponse({"detail": "Sourcing requirement not found."}, status=404)
    if requirement[7] != "active":
        return JsonResponse({"detail": "Only active sourcing requirements can be matched."}, status=409)
    page, size = _page(request)
    if page is None:
        return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
    matches = _supplier_candidates(requirement)
    start = (page - 1) * size
    return JsonResponse({
        "requirement_id": requirement_id,
        "matches": matches[start:start + size],
        "pagination": {"page": page, "page_size": size, "total": len(matches)},
        "matching_method": "deterministic catalog, HS-code, origin, destination and declared-certification rules",
        "limitations": [
            "Only active, approved and published supplier businesses are discoverable.",
            "Supplier capabilities and certifications are declarations, not independent verification.",
            "A match score is a relevance aid, not a supplier approval or guarantee."
        ],
    })


@require_http_methods(["GET", "POST"])
def supplier_qualification_collection(request, business_id):
    permission = "procurement.read" if request.method == "GET" else "procurement.write"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    if request.method == "GET":
        page, size = _page(request)
        if page is None:
            return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
        requirement_id = request.GET.get("requirement_id", "").strip()
        clauses = ["q.importer_business_id=%s"]
        params = [business_id]
        if requirement_id:
            clauses.append("q.sourcing_requirement_id=%s")
            params.append(requirement_id)
        where = " AND ".join(clauses)
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT count(*) FROM impex_supplier_qualification q WHERE {where}", params,
            )
            total = cursor.fetchone()[0]
            cursor.execute(
                f"""SELECT q.id,q.sourcing_requirement_id,q.supplier_business_id,
                           COALESCE(s.public_name,b.name),q.status,q.notes,q.fit_score,
                           q.match_reasons,q.created_at,q.updated_at
                    FROM impex_supplier_qualification q
                    JOIN impex_buyer_business b ON b.id=q.supplier_business_id
                    LEFT JOIN impex_supplier_profile s ON s.business_id=b.id
                    WHERE {where}
                    ORDER BY q.updated_at DESC,q.id LIMIT %s OFFSET %s""",
                [*params,size,(page-1)*size],
            )
            rows = cursor.fetchall()
        return JsonResponse({"qualifications": [{
            "id": r[0], "sourcing_requirement_id": r[1], "supplier_business_id": r[2],
            "supplier_name": r[3], "status": r[4], "notes": r[5], "fit_score": r[6],
            "match_reasons": _json_value(r[7], []),
            "created_at": r[8].isoformat(), "updated_at": r[9].isoformat(),
        } for r in rows], "pagination": {"page":page,"page_size":size,"total":total}})

    data, error = _json_body(request, 8192)
    if error:
        return error
    supplier_id = data.get("supplier_business_id")
    requirement_id = data.get("sourcing_requirement_id")
    if not isinstance(supplier_id, str) or not supplier_id.strip() or not isinstance(requirement_id, str) or not requirement_id.strip():
        return JsonResponse({"detail": "supplier_business_id and sourcing_requirement_id are required."}, status=400)
    requirement = _requirement(business_id, requirement_id)
    if not requirement:
        return JsonResponse({"detail": "Sourcing requirement not found."}, status=404)
    if requirement[7] != "active":
        return JsonResponse({"detail": "Only active sourcing requirements can be qualified."}, status=409)
    match = next((x for x in _supplier_candidates(requirement) if x["business_id"] == supplier_id), None)
    if not match:
        return JsonResponse({"detail": "Supplier is not currently discoverable for this sourcing requirement."}, status=404)
    status = data.get("status", "shortlisted")
    notes = data.get("notes")
    if not isinstance(status, str) or status not in QUALIFICATION_STATUSES:
        return JsonResponse({"detail": "Invalid supplier qualification status."}, status=400)
    if notes is not None and (not isinstance(notes, str) or len(notes) > 4000):
        return JsonResponse({"detail": "notes must be a string of at most 4000 characters or null."}, status=400)
    qualification_id = str(uuid.uuid4())
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_supplier_qualification
                   (id,importer_business_id,supplier_business_id,sourcing_requirement_id,
                    status,notes,fit_score,match_reasons,created_by_user_id,updated_by_user_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s)
                   ON CONFLICT (importer_business_id,sourcing_requirement_id,supplier_business_id)
                   DO UPDATE SET status=EXCLUDED.status,notes=EXCLUDED.notes,
                     fit_score=EXCLUDED.fit_score,match_reasons=EXCLUDED.match_reasons,
                     updated_by_user_id=EXCLUDED.updated_by_user_id,updated_at=now()
                   RETURNING id,sourcing_requirement_id,supplier_business_id,status,notes,
                             fit_score,match_reasons,created_at,updated_at""",
                [qualification_id,business_id,supplier_id,requirement_id,status,notes,
                 match["match_score"],json.dumps(match["match_reasons"]),
                 context["actor"]["id"],context["actor"]["id"]],
            )
            row = cursor.fetchone()
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'importer.supplier_shortlisted','supplier_qualification',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,row[0],
                 request.META.get("REMOTE_ADDR"),
                 json.dumps({"supplier_business_id":supplier_id,"sourcing_requirement_id":requirement_id,
                             "status":row[3],"fit_score":row[5]})],
            )
    return JsonResponse({"qualification": {
        "id":row[0],"sourcing_requirement_id":row[1],"supplier_business_id":row[2],
        "status":row[3],"notes":row[4],"fit_score":row[5],
        "match_reasons":_json_value(row[6],[]),
        "created_at":row[7].isoformat(),"updated_at":row[8].isoformat(),
    }}, status=201)


@require_http_methods(["PATCH"])
def supplier_qualification_detail(request, business_id, qualification_id):
    context, error = authorize_request(request, business_id, "procurement.write")
    if error:
        return error
    data, error = _json_body(request, 8192)
    if error:
        return error
    if not data or set(data) - {"status", "notes"}:
        return JsonResponse({"detail": "Only status and notes may be updated."}, status=400)
    if "status" in data and (not isinstance(data["status"], str) or data["status"] not in QUALIFICATION_STATUSES):
        return JsonResponse({"detail": "Invalid supplier qualification status."}, status=400)
    if "notes" in data and data["notes"] is not None and (
        not isinstance(data["notes"], str) or len(data["notes"]) > 4000
    ):
        return JsonResponse({"detail": "notes must be a string of at most 4000 characters or null."}, status=400)
    assignments, params = [], []
    for field in ("status", "notes"):
        if field in data:
            assignments.append(f"{field}=%s")
            params.append(data[field])
    assignments.append("updated_by_user_id=%s")
    params.append(context["actor"]["id"])
    assignments.append("updated_at=now()")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                f"""UPDATE impex_supplier_qualification SET {', '.join(assignments)}
                    WHERE id=%s AND importer_business_id=%s
                    RETURNING id,sourcing_requirement_id,supplier_business_id,status,notes,
                              fit_score,match_reasons,created_at,updated_at""",
                [*params,qualification_id,business_id],
            )
            row = cursor.fetchone()
            if not row:
                return JsonResponse({"detail": "Supplier qualification not found."}, status=404)
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'importer.supplier_qualification_updated','supplier_qualification',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,qualification_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"updated_fields":sorted(data)})],
            )
    return JsonResponse({"qualification": {
        "id":row[0],"sourcing_requirement_id":row[1],"supplier_business_id":row[2],
        "status":row[3],"notes":row[4],"fit_score":row[5],
        "match_reasons":_json_value(row[6],[]),
        "created_at":row[7].isoformat(),"updated_at":row[8].isoformat(),
    }})


SUPPLIER_TYPES={"manufacturer","trader","distributor","exporter","service_provider"}


def _short_filter(request,key,limit=120):
    value=request.GET.get(key,"").strip()
    if len(value)>limit:
        raise ValueError(f"{key} must be at most {limit} characters.")
    return value


@require_http_methods(["GET"])
def supplier_discovery(request,business_id):
    context,error=authorize_request(request,business_id,"procurement.read")
    if error:
        return error
    page,size=_page(request)
    if page is None:
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    try:
        query=_short_filter(request,"q")
        country=_short_filter(request,"country",2).upper()
        supplier_type=_short_filter(request,"type",32)
        product_id=_short_filter(request,"product_id",100)
        category_id=_short_filter(request,"category_id",100)
        hs_code_id=_short_filter(request,"hs_code_id",100)
        origin=_short_filter(request,"origin_country",2).upper()
        capability=_short_filter(request,"capability")
        certification=_short_filter(request,"certification")
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    if country and (len(country)!=2 or not country.isalpha()):
        return JsonResponse({"detail":"country must be a two-letter code."},status=400)
    if origin and (len(origin)!=2 or not origin.isalpha()):
        return JsonResponse({"detail":"origin_country must be a two-letter code."},status=400)
    if supplier_type and supplier_type not in SUPPLIER_TYPES:
        return JsonResponse({"detail":"Unsupported supplier type."},status=400)
    manufacturer_only=request.GET.get("manufacturer_only","").lower()
    if manufacturer_only not in {"","true","false"}:
        return JsonResponse({"detail":"manufacturer_only must be true or false."},status=400)

    listing_clauses=["l.publication_status='published'","l.status NOT IN ('suspended','removed','inactive')","p.is_active=true"]
    listing_params=[]
    for value,column in ((product_id,"l.product_id"),(category_id,"p.category_id"),(hs_code_id,"p.hs_code_id"),(origin,"l.origin_country")):
        if value:
            listing_clauses.append(f"{column}=%s")
            listing_params.append(value)
    if query:
        listing_clauses.append("(p.name ILIKE %s OR COALESCE(l.title,'') ILIKE %s OR COALESCE(l.manufacturer_name,'') ILIKE %s)")
        listing_params.extend([f"%{query}%"]*3)
    listing_where=" AND ".join(listing_clauses)

    clauses=[
        "b.status='active'","b.deleted_at IS NULL","b.verification_status='approved'",
        "s.publication_status='published'"
    ]
    params=[]
    if country:
        clauses.append("s.country_code=%s");params.append(country)
    if supplier_type:
        clauses.append("s.supplier_type=%s");params.append(supplier_type)
    if capability:
        clauses.append("""EXISTS (SELECT 1 FROM jsonb_array_elements_text(s.capabilities) c(value)
                                   WHERE c.value ILIKE %s)""")
        params.append(f"%{capability}%")
    if certification:
        clauses.append("""EXISTS (SELECT 1 FROM jsonb_array_elements_text(s.certifications) c(value)
                                   WHERE c.value ILIKE %s)""")
        params.append(f"%{certification}%")
    manufacturer_clause="""(s.supplier_type='manufacturer' OR EXISTS (
        SELECT 1 FROM impex_supplier_listing ml
        WHERE ml.supplier_business_id=b.id AND ml.publication_status='published'
          AND ml.status NOT IN ('suspended','removed','inactive') AND ml.is_manufacturer=true))"""
    if manufacturer_only=="true":
        clauses.append(manufacturer_clause)
    elif manufacturer_only=="false":
        clauses.append("NOT "+manufacturer_clause)
    if product_id or category_id or hs_code_id or origin:
        clauses.append(f"""EXISTS (
            SELECT 1 FROM impex_supplier_listing l JOIN impex_product p ON p.id=l.product_id
            WHERE l.supplier_business_id=b.id AND {listing_where})""")
        params.extend(listing_params)
    elif query:
        clauses.append("""(
            COALESCE(s.public_name,b.name) ILIKE %s OR b.name ILIKE %s OR
            COALESCE(s.description,'') ILIKE %s OR COALESCE(s.city,'') ILIKE %s OR
            EXISTS (SELECT 1 FROM impex_supplier_listing l JOIN impex_product p ON p.id=l.product_id
                    WHERE l.supplier_business_id=b.id AND """+listing_where+"))")
        params.extend([f"%{query}%"]*4)
        params.extend(listing_params)
    where=" AND ".join(clauses)

    with connection.cursor() as cursor:
        cursor.execute(
            f"""SELECT count(*) FROM impex_supplier_profile s
                JOIN impex_buyer_business b ON b.id=s.business_id WHERE {where}""",params)
        total=cursor.fetchone()[0]
        cursor.execute(
            f"""SELECT b.id,COALESCE(s.public_name,b.name),b.name,b.country_code,s.supplier_type,
                       s.description,s.city,s.region,s.website,s.capabilities,s.certifications,
                       count(DISTINCT l.id),bool_or(l.is_manufacturer)
                FROM impex_supplier_profile s
                JOIN impex_buyer_business b ON b.id=s.business_id
                LEFT JOIN impex_supplier_listing l ON l.supplier_business_id=b.id
                  AND l.publication_status='published'
                  AND l.status NOT IN ('suspended','removed','inactive')
                WHERE {where}
                GROUP BY b.id,s.business_id,s.public_name,b.name,b.country_code,s.supplier_type,
                         s.description,s.city,s.region,s.website,s.capabilities,s.certifications
                ORDER BY COALESCE(s.public_name,b.name),b.id
                LIMIT %s OFFSET %s""",[ *params,size,(page-1)*size])
        rows=cursor.fetchall()
        supplier_ids=[r[0] for r in rows]
        listing_map={bid:[] for bid in supplier_ids}
        if supplier_ids:
            cursor.execute(
                f"""SELECT supplier_business_id,id,product_id,product_name,sku,title,description,
                           origin_country,lead_time_days,is_manufacturer,currency,unit_price,unit,min_quantity,
                           valid_until
                    FROM (
                      SELECT l.supplier_business_id,l.id,l.product_id,p.name AS product_name,l.sku,
                             l.title,l.description,l.origin_country,l.lead_time_days,l.is_manufacturer,
                             op.currency,op.unit_price,op.unit,op.min_quantity,op.valid_until,
                             row_number() OVER (PARTITION BY l.supplier_business_id ORDER BY p.name,l.id) AS rn
                      FROM impex_supplier_listing l
                      JOIN impex_product p ON p.id=l.product_id
                      LEFT JOIN LATERAL (
                        SELECT candidate.currency,candidate.unit_price,candidate.unit,
                               candidate.min_quantity,candidate.valid_until
                        FROM impex_offer_price candidate
                        WHERE candidate.supplier_listing_id=l.id
                          AND candidate.source_status IN ('declared','verified')
                          AND (candidate.valid_from IS NULL OR candidate.valid_from<=CURRENT_DATE)
                          AND (candidate.valid_until IS NULL OR candidate.valid_until>=CURRENT_DATE)
                        ORDER BY candidate.created_at DESC,candidate.id DESC LIMIT 1
                      ) op ON true
                      WHERE l.supplier_business_id=ANY(%s) AND {listing_where}
                    ) candidates WHERE rn<=5
                    ORDER BY product_name,id""",[supplier_ids,*listing_params])
            for r in cursor.fetchall():
                listing_map[r[0]].append({
                    "id":r[1],"product_id":r[2],"product_name":r[3],"sku":r[4],
                    "title":r[5],"description":r[6],"origin_country":r[7].strip() if r[7] else None,
                    "lead_time_days":r[8],"manufacturer_declared":r[9],
                    "current_offer":({"currency":r[10].strip(),"unit_price":str(r[11]),
                        "unit":r[12],"min_quantity":str(r[13]),"valid_until":r[14].isoformat() if r[14] else None}
                        if r[10] else None)
                })
    suppliers=[]
    for r in rows:
        reasons=["Company verification approved","Supplier profile published"]
        if r[4]=="manufacturer" or r[12]:
            reasons.append("Supplier declares manufacturer capability")
        if product_id or category_id or hs_code_id or origin:
            reasons.append("At least one published listing matches the selected product filters")
        if capability:
            reasons.append("Declared capability matches the requested term")
        if certification:
            reasons.append("Declared certification matches the requested term")
        suppliers.append({
            "business_id":r[0],"name":r[1],"legal_name":r[2],"country_code":r[3].strip(),
            "supplier_type":r[4],"description":r[5],"city":r[6],"region":r[7],"website":r[8],
            "capabilities":_json_value(r[9],[]),"certifications":_json_value(r[10],[]),
            "published_listing_count":r[11],"manufacturer_declared":(r[4]=="manufacturer" or bool(r[12])),
            "discovery_source":"IMPEX verified supplier marketplace",
            "match_reasons":reasons,"matching_listings":listing_map[r[0]]
        })
    return JsonResponse({"suppliers":suppliers,"pagination":{"page":page,"page_size":size,"total":total}})
