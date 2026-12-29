from __future__ import annotations

import json
import uuid

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .authorization import ROLE_PERMISSIONS, authorize_request
from .security import current_session, enforce_rate_limit, RateLimitExceeded


def _rate_error(exc):
    response = JsonResponse({"detail": "Too many attempts. Please try again later."}, status=429)
    response["Retry-After"] = str(exc.retry_after)
    return response


@require_GET
def list_businesses(request):
    actor = current_session(request)
    if not actor:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT b.id, b.name, b.country_code, b.status, m.role, m.member_number
               FROM impex_buyer_membership m
               JOIN impex_buyer_business b ON b.id = m.business_id
               WHERE m.actor_id = %s AND m.status = 'active' AND m.deleted_at IS NULL
                 AND b.status = 'active' AND b.deleted_at IS NULL
               ORDER BY b.name, b.id""",
            [actor["id"]],
        )
        rows = cursor.fetchall()
    return JsonResponse({"businesses": [
        {"id": r[0], "name": r[1], "country_code": r[2], "status": r[3],
         "role": r[4], "member_number": r[5],
         "permissions": sorted(ROLE_PERMISSIONS.get(r[4], set()))}
        for r in rows
    ]})


@require_GET
def business_context(request, business_id):
    context, error = authorize_request(request, business_id)
    if error:
        return error
    return JsonResponse({"business": {
        "id": context["business_id"], "name": context["business_name"],
        "legal_name": context["legal_name"], "country_code": context["country_code"],
        "status": context["business_status"],
    }, "membership": {
        "id": context["membership_id"], "role": context["role"],
        "member_number": context["member_number"],
    }, "permissions": context["permissions"]})


@require_GET
def list_members(request, business_id):
    context, error = authorize_request(request, business_id, "members.read")
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT m.id, m.actor_id, u.email, u.first_name, u.last_name,
                      m.role, m.member_number, m.created_at
               FROM impex_buyer_membership m
               JOIN impex_user u ON u.id = m.actor_id
               WHERE m.business_id = %s AND m.status = 'active'
                 AND m.deleted_at IS NULL AND u.deleted_at IS NULL
               ORDER BY m.created_at, m.id""",
            [business_id],
        )
        rows = cursor.fetchall()
    return JsonResponse({"members": [
        {"membership_id": r[0], "user_id": r[1], "email": r[2],
         "first_name": r[3], "last_name": r[4], "role": r[5],
         "member_number": r[6], "joined_at": r[7].isoformat()}
        for r in rows
    ]})


@require_POST
def revoke_member(request, business_id, membership_id):
    try:
        enforce_rate_limit("business-membership-revoke", request, limit=20, window_seconds=3600)
    except RateLimitExceeded as exc:
        return _rate_error(exc)
    with transaction.atomic():
        context, error = authorize_request(request, business_id, "members.manage", lock=True)
        if error:
            return error
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id, role, actor_id FROM impex_buyer_membership
                   WHERE id = %s AND business_id = %s AND status = 'active'
                     AND deleted_at IS NULL FOR UPDATE""",
                [membership_id, business_id],
            )
            target = cursor.fetchone()
            if not target:
                return JsonResponse({"detail": "Membership not found."}, status=404)
            if target[1] == "owner":
                return JsonResponse({"detail": "Owner memberships cannot be revoked through this endpoint."}, status=409)
            cursor.execute(
                """UPDATE impex_buyer_membership SET status = 'revoked', updated_at = now()
                   WHERE id = %s AND status = 'active'""",
                [membership_id],
            )
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id, actor_user_id, business_id, action, target_type, target_id, ip_address, metadata)
                   VALUES (%s, %s, %s, 'business.membership_revoked', 'business_membership',
                           %s, %s, %s::jsonb)""",
                [str(uuid.uuid4()), context["actor"]["id"], business_id, membership_id,
                 request.META.get("REMOTE_ADDR"),
                 json.dumps({"revoked_actor_id": target[2], "revoked_role": target[1]})],
            )
    return JsonResponse({"detail": "Business membership revoked."})


@require_POST
def change_member_role(request, business_id, membership_id):
    try:
        enforce_rate_limit("business-membership-role-change", request, limit=20, window_seconds=3600)
    except RateLimitExceeded as exc:
        return _rate_error(exc)
    if request.content_type != "application/json" or len(request.body) > 8192:
        return JsonResponse({"detail": "A JSON request body is required."}, status=400)
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"detail": "Request body must be valid JSON."}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"detail": "JSON body must be an object."}, status=400)
    role = data.get("role")
    assignable = {"procurement_manager", "buyer", "finance", "viewer"}
    if not isinstance(role, str) or role not in assignable:
        return JsonResponse({"detail": "Membership role is not assignable."}, status=400)
    with transaction.atomic():
        context, error = authorize_request(request, business_id, "members.manage", lock=True)
        if error:
            return error
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id, role, actor_id FROM impex_buyer_membership
                   WHERE id = %s AND business_id = %s AND status = 'active'
                     AND deleted_at IS NULL FOR UPDATE""",
                [membership_id, business_id],
            )
            target = cursor.fetchone()
            if not target:
                return JsonResponse({"detail": "Membership not found."}, status=404)
            if target[1] == "owner":
                return JsonResponse({"detail": "Owner role cannot be changed through this endpoint."}, status=409)
            cursor.execute(
                """UPDATE impex_buyer_membership SET role = %s, updated_at = now()
                   WHERE id = %s AND status = 'active'""",
                [role, membership_id],
            )
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id, actor_user_id, business_id, action, target_type, target_id, ip_address, metadata)
                   VALUES (%s, %s, %s, 'business.membership_role_changed', 'business_membership',
                           %s, %s, %s::jsonb)""",
                [str(uuid.uuid4()), context["actor"]["id"], business_id, membership_id,
                 request.META.get("REMOTE_ADDR"),
                 json.dumps({"member_actor_id": target[2], "previous_role": target[1], "new_role": role})],
            )
    return JsonResponse({"detail": "Business membership role updated.", "role": role})


@require_POST
def create_business(request):
    """Create a business, its owner membership and member counter atomically."""
    try:
        enforce_rate_limit("business-create", request, limit=10, window_seconds=3600)
    except RateLimitExceeded as exc:
        return _rate_error(exc)

    actor = current_session(request)
    if not actor:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if request.content_type != "application/json" or len(request.body) > 8192:
        return JsonResponse({"detail": "A JSON request body is required."}, status=400)
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"detail": "Request body must be valid JSON."}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"detail": "JSON body must be an object."}, status=400)

    name = data.get("name")
    country_code = data.get("country_code")
    legal_name = data.get("legal_name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 160:
        return JsonResponse({"detail": "Business name is required and must be at most 160 characters."}, status=400)
    if not isinstance(country_code, str) or len(country_code.strip()) != 2 or not country_code.strip().isalpha():
        return JsonResponse({"detail": "A two-letter country_code is required."}, status=400)
    if legal_name is not None and (not isinstance(legal_name, str) or len(legal_name.strip()) > 200):
        return JsonResponse({"detail": "legal_name must be a string of at most 200 characters."}, status=400)

    business_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    clean_name = name.strip()
    clean_country = country_code.strip().upper()
    clean_legal_name = legal_name.strip() or None if isinstance(legal_name, str) else None

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_buyer_business
                   (id, name, legal_name, country_code, status, created_by_actor_id)
                   VALUES (%s, %s, %s, %s, 'active', %s)""",
                [business_id, clean_name, clean_legal_name, clean_country, actor["id"]],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_membership
                   (id, business_id, actor_id, role, status, member_number)
                   VALUES (%s, %s, %s, 'owner', 'active', 'MEM-000001')""",
                [membership_id, business_id, actor["id"]],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_member_counter (business_id, last_number)
                   VALUES (%s, 1)""",
                [business_id],
            )
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id, actor_user_id, business_id, action, target_type, target_id, ip_address, metadata)
                   VALUES (%s, %s, %s, 'business.created', 'business', %s, %s, %s::jsonb)""",
                [str(uuid.uuid4()), actor["id"], business_id, business_id,
                 request.META.get("REMOTE_ADDR"),
                 json.dumps({"name": clean_name, "country_code": clean_country})],
            )

    return JsonResponse({
        "business": {
            "id": business_id, "name": clean_name, "legal_name": clean_legal_name,
            "country_code": clean_country, "status": "active",
        },
        "membership": {
            "id": membership_id, "role": "owner", "member_number": "MEM-000001",
        },
        "permissions": sorted(ROLE_PERMISSIONS["owner"]),
    }, status=201)


@require_http_methods(["GET", "POST"])
def business_collection(request):
    if request.method == "POST":
        return create_business(request)
    return list_businesses(request)
