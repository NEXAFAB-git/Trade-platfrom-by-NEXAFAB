from __future__ import annotations

import json
import uuid
from decimal import Decimal, InvalidOperation
from datetime import date

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page


IMPORTER_TYPES = {"manufacturer", "wholesaler", "retailer", "distributor", "trading_company", "other"}
REQUIREMENT_STATUSES = {"draft", "active", "paused", "closed", "cancelled"}


def _parse_iso_date(value):
    if not isinstance(value, str):
        raise ValueError("Date must use YYYY-MM-DD.")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Date must use YYYY-MM-DD.")
    return parsed


def _string_list(value, field, max_items=50, max_length=100):
    if not isinstance(value, list) or len(value) > max_items:
        raise ValueError(f"{field} must be an array with at most {max_items} items.")
    result = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > max_length:
            raise ValueError(f"Every {field} item must be a non-empty string of at most {max_length} characters.")
        result.append(item.strip().upper() if len(item.strip()) == 2 else item.strip())
    if len(set(result)) != len(result):
        raise ValueError(f"{field} must not contain duplicates.")
    return result


def _country_list(value, field):
    countries = _string_list(value, field, max_length=2)
    if any(len(country) != 2 or not country.isalpha() for country in countries):
        raise ValueError(f"{field} must contain only two-letter country codes.")
    return [country.upper() for country in countries]


def _json_value(value, default):
    """Normalize JSONB values returned by the configured database driver."""
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return default
    return value


def _profile(row):
    return {
        "business_id": row[0], "importer_type": row[1],
        "importing_countries": _json_value(row[2], []), "destination_markets": _json_value(row[3], []),
        "preferred_origins": _json_value(row[4], []), "product_categories": _json_value(row[5], []),
        "annual_import_volume_band": row[6], "preferred_trade_terms": _json_value(row[7], []),
        "profile_status": row[8], "created_at": row[9].isoformat(),
        "updated_at": row[10].isoformat(),
    }


@require_http_methods(["GET", "PUT"])
def importer_profile(request, business_id):
    permission = "procurement.read" if request.method == "GET" else "procurement.write"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    if request.method == "GET":
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT business_id, importer_type, importing_countries, destination_markets,
                          preferred_origins, product_categories, annual_import_volume_band,
                          preferred_trade_terms, profile_status, created_at, updated_at
                   FROM impex_importer_profile WHERE business_id=%s""", [business_id])
            row = cursor.fetchone()
        if not row:
            return JsonResponse({"detail": "Importer profile not found."}, status=404)
        return JsonResponse({"profile": _profile(row)})

    data, error = _json_body(request, 16384)
    if error:
        return error
    if "profile_status" in data:
        context, error = authorize_request(request, business_id, "importer.lifecycle.manage")
        if error:
            return error
    allowed_fields = {
        "importer_type", "importing_countries", "destination_markets",
        "preferred_origins", "product_categories", "annual_import_volume_band",
        "preferred_trade_terms", "profile_status",
    }
    if set(data) - allowed_fields:
        return JsonResponse({"detail": "Unsupported importer profile fields."}, status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT business_id, importer_type, importing_countries, destination_markets,
                          preferred_origins, product_categories, annual_import_volume_band,
                          preferred_trade_terms, profile_status, created_at, updated_at
                   FROM impex_importer_profile WHERE business_id=%s FOR UPDATE""",
                [business_id],
            )
            current = cursor.fetchone()
            current_values = {
                "importer_type": current[1] if current else "trading_company",
                "importing_countries": _json_value(current[2], []) if current else [],
                "destination_markets": _json_value(current[3], []) if current else [],
                "preferred_origins": _json_value(current[4], []) if current else [],
                "product_categories": _json_value(current[5], []) if current else [],
                "annual_import_volume_band": current[6] if current else None,
                "preferred_trade_terms": _json_value(current[7], []) if current else [],
                "profile_status": current[8] if current else "draft",
            }
            values = {key: data[key] if key in data else current_values[key] for key in allowed_fields}
            importer_type = values["importer_type"]
            if not isinstance(importer_type, str) or importer_type not in IMPORTER_TYPES:
                return JsonResponse({"detail": "Unsupported importer_type."}, status=400)
            try:
                arrays = {
                    "importing_countries": _country_list(values["importing_countries"], "importing_countries"),
                    "destination_markets": _country_list(values["destination_markets"], "destination_markets"),
                    "preferred_origins": _country_list(values["preferred_origins"], "preferred_origins"),
                    "product_categories": _string_list(values["product_categories"], "product_categories"),
                    "preferred_trade_terms": _string_list(values["preferred_trade_terms"], "preferred_trade_terms"),
                }
            except ValueError as exc:
                return JsonResponse({"detail": str(exc)}, status=400)
            volume = values["annual_import_volume_band"]
            if volume is not None and (not isinstance(volume, str) or len(volume.strip()) > 80):
                return JsonResponse({"detail": "annual_import_volume_band must be a string of at most 80 characters."}, status=400)
            profile_status = values["profile_status"]
            if not isinstance(profile_status, str) or profile_status not in {"draft", "active", "suspended"}:
                return JsonResponse({"detail": "Invalid importer profile_status."}, status=400)
            cursor.execute(
                """INSERT INTO impex_importer_profile
                   (business_id,importer_type,importing_countries,destination_markets,
                    preferred_origins,product_categories,annual_import_volume_band,
                    preferred_trade_terms,profile_status)
                   VALUES (%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s::jsonb,%s)
                   ON CONFLICT (business_id) DO UPDATE SET
                    importer_type=EXCLUDED.importer_type,
                    importing_countries=EXCLUDED.importing_countries,
                    destination_markets=EXCLUDED.destination_markets,
                    preferred_origins=EXCLUDED.preferred_origins,
                    product_categories=EXCLUDED.product_categories,
                    annual_import_volume_band=EXCLUDED.annual_import_volume_band,
                    preferred_trade_terms=EXCLUDED.preferred_trade_terms,
                    profile_status=EXCLUDED.profile_status,
                    updated_at=now()
                   RETURNING business_id, importer_type, importing_countries, destination_markets,
                    preferred_origins, product_categories, annual_import_volume_band,
                    preferred_trade_terms, profile_status, created_at, updated_at""",
                [business_id, importer_type, json.dumps(arrays["importing_countries"]),
                 json.dumps(arrays["destination_markets"]), json.dumps(arrays["preferred_origins"]),
                 json.dumps(arrays["product_categories"]), volume.strip() if volume else None,
                 json.dumps(arrays["preferred_trade_terms"]), profile_status])
            row = cursor.fetchone()
            role_status = "active" if row[8] == "active" else "suspended" if row[8] == "suspended" else "inactive"
            cursor.execute(
                """INSERT INTO impex_business_trade_role (id,business_id,role,status)
                   VALUES (%s,%s,'importer',%s)
                   ON CONFLICT (business_id,role) DO UPDATE
                   SET status=EXCLUDED.status, updated_at=now()""",
                [str(uuid.uuid4()), business_id, role_status])
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'business.importer_profile_saved','importer_profile',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()), context["actor"]["id"], business_id, business_id,
                 request.META.get("REMOTE_ADDR"),
                 json.dumps({"importer_type": importer_type, "profile_status": row[8]})])
    return JsonResponse({"profile": _profile(row)}, status=200)


def _requirement(row):
    return {
        "id": row[0], "importer_business_id": row[1], "product_id": row[2],
        "hs_code_id": row[3], "product_name": row[4], "specifications": row[5],
        "quantity": str(row[6]), "unit": row[7],
        "target_unit_price": str(row[8]) if row[8] is not None else None,
        "target_currency": row[9], "origin_countries": row[10],
        "destination_country": row[11], "required_certifications": row[12],
        "target_delivery_date": row[13].isoformat() if row[13] else None,
        "status": row[14], "visibility": row[15],
        "created_at": row[16].isoformat(), "updated_at": row[17].isoformat(),
    }


REQUIREMENT_SELECT = """SELECT id,importer_business_id,product_id,hs_code_id,product_name,
 specifications,quantity,unit,target_unit_price,target_currency,origin_countries,
 destination_country,required_certifications,target_delivery_date,status,visibility,
 created_at,updated_at FROM impex_importer_sourcing_requirement"""


@require_http_methods(["GET", "POST"])
def sourcing_requirement_collection(request, business_id):
    permission = "procurement.read" if request.method == "GET" else "procurement.write"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    if request.method == "GET":
        page, size = _page(request)
        if page is None:
            return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM impex_importer_sourcing_requirement WHERE importer_business_id=%s",
                [business_id],
            )
            total = cursor.fetchone()[0]
            cursor.execute(
                REQUIREMENT_SELECT + " WHERE importer_business_id=%s ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
                [business_id, size, (page - 1) * size],
            )
            rows = cursor.fetchall()
        return JsonResponse({
            "requirements": [_requirement(row) for row in rows],
            "pagination": {"page": page, "page_size": size, "total": total},
        })

    data, error = _json_body(request, 32768)
    if error:
        return error
    product_name = data.get("product_name")
    unit = data.get("unit")
    destination = data.get("destination_country")
    if not isinstance(product_name, str) or not product_name.strip() or len(product_name.strip()) > 200:
        return JsonResponse({"detail": "product_name is required (maximum 200 characters)."}, status=400)
    if not isinstance(unit, str) or not unit.strip() or len(unit.strip()) > 32:
        return JsonResponse({"detail": "unit is required (maximum 32 characters)."}, status=400)
    if not isinstance(destination, str) or len(destination.strip()) != 2 or not destination.isalpha():
        return JsonResponse({"detail": "destination_country must be a two-letter country code."}, status=400)
    try:
        quantity = Decimal(str(data.get("quantity")))
        if not quantity.is_finite() or quantity <= 0 or quantity > Decimal("999999999999.999999"):
            raise InvalidOperation
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"detail": "quantity must be a positive finite number."}, status=400)
    price = data.get("target_unit_price")
    currency = data.get("target_currency")
    if price is not None:
        try:
            price = Decimal(str(price))
            if not price.is_finite() or price < 0 or price > Decimal("999999999999.999999"):
                raise InvalidOperation
        except (InvalidOperation, TypeError, ValueError):
            return JsonResponse({"detail": "target_unit_price must be a non-negative finite number."}, status=400)
        if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha():
            return JsonResponse({"detail": "A supported three-letter target_currency is required with target_unit_price."}, status=400)
    elif currency is not None:
        return JsonResponse({"detail": "target_currency requires target_unit_price."}, status=400)
    specs = data.get("specifications", {})
    if not isinstance(specs, dict) or len(json.dumps(specs)) > 12000:
        return JsonResponse({"detail": "specifications must be a JSON object up to 12 KB."}, status=400)
    try:
        origins = _country_list(data.get("origin_countries", []), "origin_countries")
        certs = _string_list(data.get("required_certifications", []), "required_certifications")
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    delivery = data.get("target_delivery_date")
    if delivery is not None:
        try:
            delivery = _parse_iso_date(delivery)
        except (TypeError, ValueError):
            return JsonResponse({"detail": "target_delivery_date must use YYYY-MM-DD."}, status=400)
    status = data.get("status", "draft")
    visibility = data.get("visibility", "private")
    if not isinstance(status, str) or status not in REQUIREMENT_STATUSES or not isinstance(visibility, str) or visibility not in {"private", "shared"}:
        return JsonResponse({"detail": "Invalid requirement status or visibility."}, status=400)
    product_id = data.get("product_id")
    hs_code_id = data.get("hs_code_id")
    if product_id is not None and (
        not isinstance(product_id, str) or not product_id.strip()
    ):
        return JsonResponse({"detail": "product_id must be a non-empty string or null."}, status=400)
    if hs_code_id is not None and (
        not isinstance(hs_code_id, str) or not hs_code_id.strip()
    ):
        return JsonResponse({"detail": "hs_code_id must be a non-empty string or null."}, status=400)
    requirement_id = str(uuid.uuid4())
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT profile_status FROM impex_importer_profile WHERE business_id=%s FOR UPDATE",
                [business_id],
            )
            profile = cursor.fetchone()
            if not profile:
                return JsonResponse({"detail": "Create the importer profile before adding sourcing requirements."}, status=409)
            if profile[0] == "suspended":
                return JsonResponse({"detail": "Sourcing requirements are unavailable while the importer profile is suspended."}, status=409)
            if (status == "active" or visibility == "shared") and profile[0] != "active":
                return JsonResponse({"detail": "Activate the importer profile before creating active or shared sourcing requirements."}, status=409)
            if product_id:
                cursor.execute("SELECT 1 FROM impex_product WHERE id=%s AND is_active", [product_id])
                if not cursor.fetchone():
                    return JsonResponse({"detail": "Active catalog product not found."}, status=400)
            if hs_code_id:
                cursor.execute("SELECT 1 FROM impex_hs_code WHERE id=%s AND is_active", [hs_code_id])
                if not cursor.fetchone():
                    return JsonResponse({"detail": "Active HS code not found."}, status=400)
            cursor.execute(
                """INSERT INTO impex_importer_sourcing_requirement
                   (id,importer_business_id,product_id,hs_code_id,product_name,specifications,
                    quantity,unit,target_unit_price,target_currency,origin_countries,
                    destination_country,required_certifications,target_delivery_date,status,
                    visibility,created_by_user_id)
                   VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s,%s,%s,%s)
                   RETURNING id""",
                [requirement_id,business_id,product_id,hs_code_id,product_name.strip(),
                 json.dumps(specs),str(quantity),unit.strip(),str(price) if price is not None else None,
                 currency.upper() if currency else None,json.dumps(origins),destination.upper(),
                 json.dumps(certs),delivery,status,visibility,context["actor"]["id"]])
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'importer.sourcing_requirement_created','sourcing_requirement',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,requirement_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"product_name":product_name.strip(),"status":status})])
            cursor.execute(REQUIREMENT_SELECT + " WHERE id=%s", [requirement_id])
            row = cursor.fetchone()
    return JsonResponse({"requirement": _requirement(row)}, status=201)


@require_http_methods(["GET", "PATCH"])
def sourcing_requirement_detail(request, business_id, requirement_id):
    permission = "procurement.read" if request.method == "GET" else "procurement.write"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(REQUIREMENT_SELECT + " WHERE id=%s AND importer_business_id=%s",
                       [requirement_id,business_id])
        row = cursor.fetchone()
    if not row:
        return JsonResponse({"detail": "Sourcing requirement not found."}, status=404)
    if request.method == "GET":
        return JsonResponse({"requirement": _requirement(row)})
    data, error = _json_body(request, 8192)
    if error:
        return error
    allowed = {"status", "visibility", "target_delivery_date"}
    if not data or set(data) - allowed:
        return JsonResponse({"detail": "Only status, visibility and target_delivery_date may be updated."}, status=400)
    assignments, params = [], []
    if "status" in data:
        if not isinstance(data["status"], str) or data["status"] not in REQUIREMENT_STATUSES:
            return JsonResponse({"detail": "Invalid requirement status."}, status=400)
        assignments.append("status=%s"); params.append(data["status"])
    if "visibility" in data:
        if not isinstance(data["visibility"], str) or data["visibility"] not in {"private", "shared"}:
            return JsonResponse({"detail": "Invalid visibility."}, status=400)
        assignments.append("visibility=%s"); params.append(data["visibility"])
    if "target_delivery_date" in data:
        value = data["target_delivery_date"]
        if value is not None:
            try:
                value = _parse_iso_date(value)
            except (TypeError, ValueError):
                return JsonResponse({"detail": "target_delivery_date must use YYYY-MM-DD or null."}, status=400)
        assignments.append("target_delivery_date=%s"); params.append(value)
    assignments.append("updated_at=now()")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                REQUIREMENT_SELECT + " WHERE id=%s AND importer_business_id=%s FOR UPDATE",
                [requirement_id, business_id],
            )
            current = cursor.fetchone()
            if not current:
                return JsonResponse({"detail": "Sourcing requirement not found."}, status=404)
            cursor.execute(
                "SELECT profile_status FROM impex_importer_profile WHERE business_id=%s FOR UPDATE",
                [business_id],
            )
            profile = cursor.fetchone()
            activating = data.get("status") == "active" and current[14] != "active"
            sharing = data.get("visibility") == "shared" and current[15] != "shared"
            if not profile or (profile[0] != "active" and (activating or sharing)):
                return JsonResponse({"detail": "Activate the importer profile before making a sourcing requirement active or shared."}, status=409)
            cursor.execute(
                f"UPDATE impex_importer_sourcing_requirement SET {', '.join(assignments)} "
                "WHERE id=%s AND importer_business_id=%s RETURNING id",
                params + [requirement_id,business_id])
            if not cursor.fetchone():
                return JsonResponse({"detail": "Sourcing requirement not found."}, status=404)
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'importer.sourcing_requirement_updated','sourcing_requirement',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,requirement_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"updated_fields": sorted(data)})])
            cursor.execute(REQUIREMENT_SELECT + " WHERE id=%s", [requirement_id])
            updated = cursor.fetchone()
    return JsonResponse({"requirement": _requirement(updated)})
