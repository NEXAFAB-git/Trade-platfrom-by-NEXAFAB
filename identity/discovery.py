from __future__ import annotations

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _page, _json_value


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
        province=_short_filter(request,"province",80)
        city=_short_filter(request,"city",100)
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
    if province:
        clauses.append("lower(COALESCE(s.region,''))=lower(%s)");params.append(province)
    if city:
        clauses.append("lower(COALESCE(s.city,''))=lower(%s)");params.append(city)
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
                ORDER BY CASE WHEN s.country_code='PK' AND lower(COALESCE(s.region,''))='punjab' THEN 0 ELSE 1 END,COALESCE(s.public_name,b.name),b.id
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
            "capabilities":_json_value(r[9]),"certifications":_json_value(r[10]),
            "published_listing_count":r[11],"manufacturer_declared":(r[4]=="manufacturer" or bool(r[12])),
            "discovery_source":"IMPEX verified supplier marketplace",
            "match_reasons":reasons,"matching_listings":listing_map[r[0]]
        })
    return JsonResponse({"suppliers":suppliers,"pagination":{"page":page,"page_size":size,"total":total}})
