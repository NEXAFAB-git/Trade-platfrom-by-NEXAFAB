from __future__ import annotations

import json
import uuid
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .security import current_session

MAX_PAGE_SIZE = 100


def _json_value(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _json_body(request, limit=16384):
    if request.content_type != "application/json" or len(request.body) > limit:
        return None, JsonResponse({"detail": "A JSON request body is required."}, status=400)
    try:
        value = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse({"detail": "Request body must be valid JSON."}, status=400)
    if not isinstance(value, dict):
        return None, JsonResponse({"detail": "JSON body must be an object."}, status=400)
    return value, None


def _page(request):
    try:
        page = max(1, int(request.GET.get("page", "1")))
        page_size = min(MAX_PAGE_SIZE, max(1, int(request.GET.get("page_size", "20"))))
    except (TypeError, ValueError):
        return None, None
    return page, page_size


def _product(row):
    return {
        "id": row[0], "name": row[1], "description": row[2],
        "category": {"id": row[3], "code": row[4], "name": row[5]} if row[3] else None,
        "hs_code": {"id": row[6], "code": row[7], "description": row[8],
                    "nomenclature": row[9], "version": row[10],
                    "jurisdiction_country": row[11]} if row[6] else None,
        "attributes": _json_value(row[12]), "created_at": row[13].isoformat(),
        "updated_at": row[14].isoformat(),
    }


@require_http_methods(["GET", "POST"])
def product_collection(request):
    if request.method == "GET":
        page, size = _page(request)
        if page is None:
            return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
        clauses = ["p.is_active = true"]
        params = []
        search = request.GET.get("q", "").strip()
        if search:
            clauses.append("(p.name ILIKE %s OR p.description ILIKE %s)")
            params.extend([f"%{search}%", f"%{search}%"])
        category_id = request.GET.get("category_id")
        if category_id:
            clauses.append("p.category_id = %s")
            params.append(category_id)
        hs_code_id = request.GET.get("hs_code_id")
        if hs_code_id:
            clauses.append("p.hs_code_id = %s")
            params.append(hs_code_id)
        where = " AND ".join(clauses)
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT count(*) FROM impex_product p WHERE {where}", params)
            total = cursor.fetchone()[0]
            cursor.execute(
                f"""SELECT p.id,p.name,p.description,c.id,c.code,c.name,
                           h.id,h.code,h.description,h.nomenclature,h.nomenclature_version,
                           h.jurisdiction_country,p.attributes,p.created_at,p.updated_at
                    FROM impex_product p
                    LEFT JOIN impex_product_category c ON c.id=p.category_id
                    LEFT JOIN impex_hs_code h ON h.id=p.hs_code_id
                    WHERE {where} ORDER BY p.name,p.id LIMIT %s OFFSET %s""",
                [*params, size, (page - 1) * size],
            )
            rows = cursor.fetchall()
        return JsonResponse({"products": [_product(r) for r in rows],
                             "pagination": {"page": page, "page_size": size, "total": total}})
    actor = current_session(request)
    if not actor:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    data, error = _json_body(request)
    if error:
        return error
    business_id = data.get("business_id")
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    name = data.get("name")
    description = data.get("description")
    attrs = data.get("attributes", {})
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 200:
        return JsonResponse({"detail": "Product name is required (max 200 characters)."}, status=400)
    if description is not None and (not isinstance(description, str) or len(description) > 10000):
        return JsonResponse({"detail": "description must be at most 10000 characters."}, status=400)
    if not isinstance(attrs, dict):
        return JsonResponse({"detail": "attributes must be a JSON object."}, status=400)
    category_id, hs_code_id = data.get("category_id"), data.get("hs_code_id")
    product_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT verification_status FROM impex_buyer_business
               WHERE id=%s AND status='active' AND deleted_at IS NULL""", [business_id],
        )
        business = cursor.fetchone()
        if not business:
            return JsonResponse({"detail": "Business not found."}, status=404)
        if business[0] != "approved":
            return JsonResponse({"detail": "Company verification must be approved before adding products to the shared catalog."}, status=409)
        if category_id:
            cursor.execute("SELECT 1 FROM impex_product_category WHERE id=%s AND is_active", [category_id])
            if not cursor.fetchone():
                return JsonResponse({"detail": "Active product category not found."}, status=400)
        if hs_code_id:
            cursor.execute("SELECT 1 FROM impex_hs_code WHERE id=%s AND is_active", [hs_code_id])
            if not cursor.fetchone():
                return JsonResponse({"detail": "Active HS code not found."}, status=400)
        cursor.execute(
            """INSERT INTO impex_product
               (id,name,description,category_id,hs_code_id,attributes,created_by_business_id)
               VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s)""",
            [product_id, name.strip(), description, category_id, hs_code_id,
             json.dumps(attrs), business_id],
        )
    return JsonResponse({"product_id": product_id, "detail": "Product created."}, status=201)


@require_http_methods(["GET"])
def category_collection(request):
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id,parent_id,code,name,description
               FROM impex_product_category WHERE is_active
               ORDER BY sort_order,name,id"""
        )
        rows = cursor.fetchall()
    return JsonResponse({"categories": [
        {"id": r[0], "parent_id": r[1], "code": r[2], "name": r[3], "description": r[4]}
        for r in rows
    ]})


@require_http_methods(["GET"])
def hs_code_collection(request):
    page, size = _page(request)
    if page is None:
        return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
    clauses = ["is_active = true"]
    params = []
    for key, column in (("q", "code"), ("country", "jurisdiction_country"),
                        ("version", "nomenclature_version"), ("nomenclature", "nomenclature")):
        value = request.GET.get(key, "").strip()
        if value:
            clauses.append(f"{column} ILIKE %s" if key == "q" else f"{column} = %s")
            params.append(f"%{value}%" if key == "q" else value.upper() if key == "country" else value)
    where = " AND ".join(clauses)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM impex_hs_code WHERE {where}", params)
        total = cursor.fetchone()[0]
        cursor.execute(
            f"""SELECT id,nomenclature,nomenclature_version,code,description,
                       jurisdiction_country,parent_id,effective_from,effective_until
                FROM impex_hs_code WHERE {where}
                ORDER BY code,jurisdiction_country NULLS FIRST LIMIT %s OFFSET %s""",
            [*params, size, (page - 1) * size],
        )
        rows = cursor.fetchall()
    return JsonResponse({"hs_codes": [
        {"id": r[0], "nomenclature": r[1], "version": r[2], "code": r[3],
         "description": r[4], "jurisdiction_country": r[5], "parent_id": r[6],
         "effective_from": r[7].isoformat() if r[7] else None,
         "effective_until": r[8].isoformat() if r[8] else None}
        for r in rows
    ], "pagination": {"page": page, "page_size": size, "total": total}})


def _supplier_profile_row(business_id, public_only=True):
    visibility = "AND b.verification_status='approved' AND s.publication_status='published' AND (s.supplier_type<>'exporter' OR s.export_readiness_status='ready')" if public_only else ""
    with connection.cursor() as cursor:
        cursor.execute(
            f"""SELECT b.id,b.name,b.legal_name,b.country_code,b.verification_status,
                       s.public_name,s.description,s.supplier_type,s.website,
                       CASE WHEN s.supplier_type='exporter' AND EXISTS (
                         SELECT 1 FROM impex_business_contact_assignment ax
                         WHERE ax.business_id=s.business_id AND ax.business_role='exporter'
                       ) THEN pc.email ELSE s.contact_email END,
                       CASE WHEN s.supplier_type='exporter' AND EXISTS (
                         SELECT 1 FROM impex_business_contact_assignment ax
                         WHERE ax.business_id=s.business_id AND ax.business_role='exporter'
                       ) THEN pc.phone ELSE s.contact_phone END,
                       s.address_line1,s.city,s.region,s.postal_code,
                       s.capabilities,s.certifications,s.publication_status
                FROM impex_buyer_business b
                JOIN impex_supplier_profile s ON s.business_id=b.id
                LEFT JOIN LATERAL (
                  SELECT c.id,c.email,c.phone
                  FROM impex_business_contact_assignment a
                  JOIN impex_business_contact c
                    ON c.id=a.contact_id AND c.business_id=a.business_id
                  WHERE a.business_id=s.business_id AND a.business_role='exporter'
                    AND a.visibility='public' AND a.is_primary=true
                    AND a.status='active' AND c.status='active'
                  ORDER BY a.updated_at DESC,a.id LIMIT 1
                ) pc ON s.supplier_type='exporter'
                WHERE b.id=%s AND b.status='active' AND b.deleted_at IS NULL {visibility}""",
            [business_id],
        )
        return cursor.fetchone()


def _verified_supplier(business_id):
    return _supplier_profile_row(business_id, public_only=True)


@require_http_methods(["GET", "PUT"])
def supplier_profile(request, business_id):
    if request.method == "GET":
        row = _verified_supplier(business_id)
        if not row:
            context, error = authorize_request(request, business_id, "business.read")
            if error:
                return JsonResponse({"detail": "Published verified supplier not found."}, status=404)
            row = _supplier_profile_row(business_id, public_only=False)
        if not row:
            return JsonResponse({"detail": "Supplier profile not found."}, status=404)
        return JsonResponse({"supplier": {
            "business_id": row[0], "name": row[5] or row[1], "legal_name": row[2],
            "country_code": row[3], "verification_status": row[4], "description": row[6],
            "supplier_type": row[7], "website": row[8], "contact_email": row[9],
            "contact_phone": row[10], "address_line1": row[11], "city": row[12],
            "region": row[13], "postal_code": row[14], "capabilities": _json_value(row[15]),
            "certifications": _json_value(row[16]), "publication_status": row[17],
        }})
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    data, error = _json_body(request)
    if error:
        return error
    allowed = {"public_name": 160, "description": 5000, "website": 500,
               "contact_email": 254, "contact_phone": 40, "address_line1": 250,
               "city": 120, "region": 120, "postal_code": 30}
    values = {}
    for field, limit in allowed.items():
        if field in data:
            value = data[field]
            if value is not None and (not isinstance(value, str) or len(value.strip()) > limit):
                return JsonResponse({"detail": f"{field} must be at most {limit} characters."}, status=400)
            values[field] = value.strip() if isinstance(value, str) and value.strip() else None
    if "supplier_type" in data:
        if not isinstance(data["supplier_type"], str) or data["supplier_type"] not in {"manufacturer", "trader", "distributor", "exporter", "service_provider"}:
            return JsonResponse({"detail": "Invalid supplier_type."}, status=400)
        values["supplier_type"] = data["supplier_type"]
    for field in ("capabilities", "certifications"):
        if field in data:
            if not isinstance(data[field], list) or len(data[field]) > 50 or any(not isinstance(v, str) or len(v) > 120 for v in data[field]):
                return JsonResponse({"detail": f"{field} must be a list of at most 50 short strings."}, status=400)
            values[field] = json.dumps(data[field])
    publication = data.get("publication_status")
    if publication is not None and (
        not isinstance(publication, str) or publication not in {"draft", "published", "suspended"}
    ):
        return JsonResponse({"detail": "Invalid publication_status."}, status=400)
    if publication:
        values["publication_status"] = publication
    if not values:
        return JsonResponse({"detail": "No supported supplier profile fields supplied."}, status=400)
    columns = ["business_id", "country_code", *values.keys()]
    placeholders = ["%s", "%s", *(["%s::jsonb" if k in {"capabilities", "certifications"} else "%s" for k in values])]
    updates = ", ".join(f"{k}=EXCLUDED.{k}" for k in values)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT country_code,verification_status FROM impex_buyer_business WHERE id=%s AND status='active' AND deleted_at IS NULL FOR UPDATE", [business_id])
            business = cursor.fetchone()
            if not business:
                return JsonResponse({"detail": "Business not found."}, status=404)
            if publication == "published" and business[1] != "approved":
                return JsonResponse({"detail": "Company verification must be approved before supplier publication."}, status=409)
            cursor.execute(
                f"""INSERT INTO impex_supplier_profile ({','.join(columns)})
                    VALUES ({','.join(placeholders)})
                    ON CONFLICT (business_id) DO UPDATE SET {updates},updated_at=now()""",
                [business_id, business[0], *values.values()],
            )
            cursor.execute(
                """INSERT INTO impex_business_trade_role (id,business_id,role,status)
                   SELECT %s,business_id,'supplier',
                          CASE WHEN publication_status='published' THEN 'active' WHEN publication_status='suspended' THEN 'suspended' ELSE 'inactive' END
                   FROM impex_supplier_profile WHERE business_id=%s
                   ON CONFLICT (business_id,role) DO UPDATE
                   SET status=EXCLUDED.status,updated_at=now()""",
                [str(uuid.uuid4()), business_id],
            )
            cursor.execute(
                "SELECT publication_status FROM impex_supplier_profile WHERE business_id=%s",
                [business_id],
            )
            saved_publication = cursor.fetchone()[0]
    return JsonResponse({"detail": "Supplier profile saved.", "publication_status": saved_publication})


@require_http_methods(["GET", "POST"])
def supplier_listing_collection(request, business_id):
    if request.method == "GET":
        context, error = authorize_request(request, business_id, "supplier.manage")
        if error:
            return error
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT l.id,l.product_id,l.sku,l.title,l.description,l.origin_country,
                          l.lead_time_days,l.status,l.publication_status
                   FROM impex_supplier_listing l WHERE l.supplier_business_id=%s
                   ORDER BY l.created_at DESC,l.id""", [business_id],
            )
            rows = cursor.fetchall()
        return JsonResponse({"listings": [
            {"id": r[0], "product_id": r[1], "sku": r[2], "title": r[3],
             "description": r[4], "origin_country": r[5], "lead_time_days": r[6],
             "status": r[7], "publication_status": r[8]} for r in rows
        ]})
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    data, error = _json_body(request)
    if error:
        return error
    product_id, sku = data.get("product_id"), data.get("sku")
    if not isinstance(product_id, str) or not isinstance(sku, str) or not sku.strip() or len(sku.strip()) > 100:
        return JsonResponse({"detail": "product_id and SKU are required."}, status=400)
    title, description = data.get("title"), data.get("description")
    origin = data.get("origin_country")
    lead = data.get("lead_time_days")
    if title is not None and (not isinstance(title, str) or len(title) > 200):
        return JsonResponse({"detail": "title must be at most 200 characters."}, status=400)
    if description is not None and (not isinstance(description, str) or len(description) > 5000):
        return JsonResponse({"detail": "description must be at most 5000 characters."}, status=400)
    if origin is not None and (not isinstance(origin, str) or len(origin) != 2 or not origin.isalpha()):
        return JsonResponse({"detail": "origin_country must be a two-letter country code."}, status=400)
    if lead is not None and (not isinstance(lead, int) or lead < 0 or lead > 3650):
        return JsonResponse({"detail": "lead_time_days must be an integer from 0 to 3650."}, status=400)
    publication = data.get("publication_status", "draft")
    if not isinstance(publication, str) or publication not in {"draft", "published"}:
        return JsonResponse({"detail": "New listings must be draft or published."}, status=400)
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM impex_product WHERE id=%s AND is_active", [product_id])
        if not cursor.fetchone():
            return JsonResponse({"detail": "Active product not found."}, status=404)
        cursor.execute("SELECT verification_status FROM impex_buyer_business WHERE id=%s AND status='active' AND deleted_at IS NULL", [business_id])
        business = cursor.fetchone()
        if not business:
            return JsonResponse({"detail": "Business not found."}, status=404)
        if publication == "published":
            cursor.execute("SELECT publication_status FROM impex_supplier_profile WHERE business_id=%s", [business_id])
            profile = cursor.fetchone()
            if business[0] != "approved" or not profile or profile[0] != "published":
                return JsonResponse({"detail": "Publish the supplier profile after company verification approval first."}, status=409)
    listing_id = str(uuid.uuid4())
    price = data.get("offer_price")
    if not isinstance(price, dict):
        return JsonResponse({"detail": "An initial offer_price object is required."}, status=400)
    try:
        amount = Decimal(str(price.get("unit_price")))
        minimum = Decimal(str(price.get("min_quantity")))
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"detail": "Offer price and minimum quantity must be valid decimals."}, status=400)
    currency, unit = price.get("currency"), price.get("unit")
    maximum = Decimal("999999999999.999999")
    if (
        not amount.is_finite() or amount < 0 or amount > maximum
        or not minimum.is_finite() or minimum <= 0 or minimum > maximum
    ):
        return JsonResponse({"detail": "unit_price and min_quantity must fit the supported numeric range."}, status=400)
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha() or not isinstance(unit, str) or not unit.strip() or len(unit) > 40:
        return JsonResponse({"detail": "A three-letter currency and unit basis are required."}, status=400)
    from datetime import date
    try:
        valid_from = date.fromisoformat(price["valid_from"]) if price.get("valid_from") else None
        valid_until = date.fromisoformat(price["valid_until"]) if price.get("valid_until") else None
    except (TypeError, ValueError):
        return JsonResponse({"detail": "Offer validity dates must use YYYY-MM-DD."}, status=400)
    if valid_from and valid_until and valid_until < valid_from:
        return JsonResponse({"detail": "valid_until cannot be earlier than valid_from."}, status=400)
    price_id = str(uuid.uuid4())
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_supplier_listing
                   (id,supplier_business_id,product_id,saleor_variant_id,saleor_warehouse_id,
                    sku,origin_country,lead_time_days,status,title,description,updated_by_user_id,publication_status)
                   VALUES (%s,%s,%s,NULL,NULL,%s,%s,%s,'active',%s,%s,%s,%s)""",
                [listing_id,business_id,product_id,sku.strip(),origin.upper() if origin else None,
                 lead,title,description,context["actor"]["id"],publication],
            )
            cursor.execute(
                """INSERT INTO impex_offer_price
                   (id,supplier_listing_id,currency,unit_price,unit,min_quantity,valid_from,valid_until)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                [price_id,listing_id,currency.upper(),amount,unit.strip(),minimum,
                 valid_from,valid_until],
            )
    return JsonResponse({"listing_id": listing_id, "offer_price_id": price_id,
                         "publication_status": publication}, status=201)


@require_http_methods(["GET"])
def public_supplier_search(request):
    page, size = _page(request)
    if page is None:
        return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
    clauses = ["b.status='active'", "b.deleted_at IS NULL", "b.verification_status='approved'",
               "s.publication_status='published'",
               "(s.supplier_type<>'exporter' OR s.export_readiness_status='ready')"]
    params = []
    for key, column in (("country", "s.country_code"), ("type", "s.supplier_type")):
        value = request.GET.get(key, "").strip()
        if value:
            clauses.append(f"{column}=%s")
            params.append(value.upper() if key == "country" else value)
    q = request.GET.get("q", "").strip()
    if q:
        clauses.append("(COALESCE(s.public_name,b.name) ILIKE %s OR s.description ILIKE %s OR s.city ILIKE %s)")
        params.extend([f"%{q}%"] * 3)
    where = " AND ".join(clauses)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM impex_supplier_profile s JOIN impex_buyer_business b ON b.id=s.business_id WHERE {where}", params)
        total = cursor.fetchone()[0]
        cursor.execute(
            f"""SELECT b.id,COALESCE(s.public_name,b.name),b.country_code,s.supplier_type,
                       s.description,s.city,s.website
                FROM impex_supplier_profile s JOIN impex_buyer_business b ON b.id=s.business_id
                WHERE {where} ORDER BY COALESCE(s.public_name,b.name),b.id
                LIMIT %s OFFSET %s""", [*params,size,(page-1)*size],
        )
        rows = cursor.fetchall()
    return JsonResponse({"suppliers": [
        {"business_id":r[0],"name":r[1],"country_code":r[2],"supplier_type":r[3],
         "description":r[4],"city":r[5],"website":r[6]} for r in rows
    ],"pagination":{"page":page,"page_size":size,"total":total}})


@require_http_methods(["GET"])
def public_supplier_listings(request, business_id):
    supplier = _verified_supplier(business_id)
    if not supplier:
        return JsonResponse({"detail": "Published verified supplier not found."}, status=404)
    page, size = _page(request)
    if page is None:
        return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT l.id,l.product_id,p.name,l.sku,l.title,l.description,
                      l.origin_country,l.lead_time_days,op.id,op.currency,
                      op.unit_price,op.unit,op.min_quantity,op.valid_from,op.valid_until
               FROM impex_supplier_listing l
               JOIN impex_product p ON p.id=l.product_id AND p.is_active
               JOIN LATERAL (
                 SELECT candidate.id,candidate.currency,candidate.unit_price,candidate.unit,
                        candidate.min_quantity,candidate.valid_from,candidate.valid_until
                 FROM impex_offer_price candidate
                 WHERE candidate.supplier_listing_id=l.id
                   AND candidate.source_status IN ('declared','verified')
                   AND (candidate.valid_from IS NULL OR candidate.valid_from<=CURRENT_DATE)
                   AND (candidate.valid_until IS NULL OR candidate.valid_until>=CURRENT_DATE)
                 ORDER BY candidate.created_at DESC,candidate.id DESC LIMIT 1
               ) op ON true
               WHERE l.supplier_business_id=%s AND l.publication_status='published'
                 AND l.status NOT IN ('suspended','removed','inactive')
               ORDER BY p.name,l.id LIMIT %s OFFSET %s""",
            [business_id,size,(page-1)*size],
        )
        rows=cursor.fetchall()
    return JsonResponse({"supplier":{"business_id":supplier[0],"name":supplier[5] or supplier[1]},
        "listings":[{"id":r[0],"product_id":r[1],"product_name":r[2],"sku":r[3],
        "title":r[4],"description":r[5],"origin_country":r[6],"lead_time_days":r[7],
        "offer_price":{"id":r[8],"currency":r[9].strip(),"unit_price":str(r[10]),
        "unit":r[11],"min_quantity":str(r[12]),"valid_from":r[13].isoformat() if r[13] else None,
        "valid_until":r[14].isoformat() if r[14] else None}} for r in rows],
        "pagination":{"page":page,"page_size":size}})


@require_http_methods(["PATCH"])
def supplier_listing_detail(request, business_id, listing_id):
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    data, error = _json_body(request)
    if error:
        return error
    allowed = {"title": 200, "description": 5000}
    values = {}
    for field, limit in allowed.items():
        if field in data:
            value = data[field]
            if value is not None and (not isinstance(value, str) or len(value) > limit):
                return JsonResponse({"detail": f"{field} must be at most {limit} characters."}, status=400)
            values[field] = value.strip() if isinstance(value, str) and value.strip() else None
    if "origin_country" in data:
        country = data["origin_country"]
        if country is not None and (not isinstance(country, str) or len(country) != 2 or not country.isalpha()):
            return JsonResponse({"detail": "origin_country must be a two-letter country code."}, status=400)
        values["origin_country"] = country.upper() if country else None
    if "lead_time_days" in data:
        lead = data["lead_time_days"]
        if lead is not None and (not isinstance(lead, int) or lead < 0 or lead > 3650):
            return JsonResponse({"detail": "lead_time_days must be an integer from 0 to 3650."}, status=400)
        values["lead_time_days"] = lead
    publication = data.get("publication_status")
    if publication is not None and (
        not isinstance(publication, str) or publication not in {"draft", "published", "paused", "removed"}
    ):
        return JsonResponse({"detail": "Invalid publication_status."}, status=400)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT b.verification_status,s.publication_status
               FROM impex_buyer_business b
               LEFT JOIN impex_supplier_profile s ON s.business_id=b.id
               WHERE b.id=%s AND b.status='active' AND b.deleted_at IS NULL""",
            [business_id],
        )
        business = cursor.fetchone()
        if not business:
            return JsonResponse({"detail": "Business not found."}, status=404)
        if publication == "published" and (business[0] != "approved" or business[1] != "published"):
            return JsonResponse({"detail": "An approved company and published supplier profile are required."}, status=409)
        if publication:
            values["publication_status"] = publication
        if not values:
            return JsonResponse({"detail": "No supported listing fields supplied."}, status=400)
        assignments = ", ".join(f"{field}=%s" for field in values)
        cursor.execute(
            f"""UPDATE impex_supplier_listing SET {assignments},updated_at=now(),
                       updated_by_user_id=%s
                WHERE id=%s AND supplier_business_id=%s AND status NOT IN ('removed','suspended')
                RETURNING id""",
            [*values.values(), context["actor"]["id"], listing_id, business_id],
        )
        if not cursor.fetchone():
            return JsonResponse({"detail": "Supplier listing not found or no longer editable."}, status=404)
    return JsonResponse({"detail": "Supplier listing updated.", "publication_status": publication})


@require_http_methods(["GET", "POST"])
def supplier_listing_offer_collection(request, business_id, listing_id):
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    if request.method == "GET":
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT p.id,p.currency,p.unit_price,p.unit,p.min_quantity,p.valid_from,
                          p.valid_until,p.source_status,p.created_at
                   FROM impex_offer_price p JOIN impex_supplier_listing l ON l.id=p.supplier_listing_id
                   WHERE l.id=%s AND l.supplier_business_id=%s
                   ORDER BY p.created_at DESC,p.id""", [listing_id,business_id],
            )
            rows = cursor.fetchall()
        if not rows:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM impex_supplier_listing WHERE id=%s AND supplier_business_id=%s", [listing_id,business_id])
                if not cursor.fetchone():
                    return JsonResponse({"detail": "Supplier listing not found."}, status=404)
        return JsonResponse({"offers": [
            {"id":r[0],"currency":r[1].strip(),"unit_price":str(r[2]),"unit":r[3],
             "min_quantity":str(r[4]),"valid_from":r[5].isoformat() if r[5] else None,
             "valid_until":r[6].isoformat() if r[6] else None,"source_status":r[7],
             "created_at":r[8].isoformat()} for r in rows
        ]})
    data, error = _json_body(request)
    if error:
        return error
    try:
        amount = Decimal(str(data.get("unit_price")))
        minimum = Decimal(str(data.get("min_quantity")))
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"detail": "unit_price and min_quantity must be valid decimals."}, status=400)
    currency, unit = data.get("currency"), data.get("unit")
    maximum = Decimal("999999999999.999999")
    if (
        not amount.is_finite() or amount < 0 or amount > maximum
        or not minimum.is_finite() or minimum <= 0 or minimum > maximum
    ):
        return JsonResponse({"detail": "unit_price and min_quantity must fit the supported numeric range."}, status=400)
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha() or not isinstance(unit, str) or not unit.strip() or len(unit) > 40:
        return JsonResponse({"detail": "A three-letter currency and unit basis are required."}, status=400)
    from datetime import date
    valid_from, valid_until = data.get("valid_from"), data.get("valid_until")
    try:
        start = date.fromisoformat(valid_from) if valid_from else None
        end = date.fromisoformat(valid_until) if valid_until else None
    except (TypeError, ValueError):
        return JsonResponse({"detail": "Offer validity dates must use YYYY-MM-DD."}, status=400)
    if start and end and end < start:
        return JsonResponse({"detail": "valid_until cannot be earlier than valid_from."}, status=400)
    price_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id FROM impex_supplier_listing
               WHERE id=%s AND supplier_business_id=%s AND status NOT IN ('removed','suspended')""",
            [listing_id, business_id],
        )
        if not cursor.fetchone():
            return JsonResponse({"detail": "Supplier listing not found or no longer editable."}, status=404)
        cursor.execute(
            """INSERT INTO impex_offer_price
               (id,supplier_listing_id,currency,unit_price,unit,min_quantity,valid_from,valid_until)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            [price_id, listing_id, currency.upper(), amount, unit.strip(), minimum, start, end],
        )
    return JsonResponse({"offer_price_id": price_id, "detail": "Offer price added."}, status=201)
