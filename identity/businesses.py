from __future__ import annotations

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .authorization import (
    ROLE_PERMISSIONS, permissions_for_role, resolve_business_membership,
)
from .security import current_session


def _error(message, status):
    return JsonResponse({"detail": message}, status=status)


@require_GET
def my_businesses(request):
    session = current_session(request)
    if not session:
        return _error("Authentication required.", 401)
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT b.id, b.name, b.country_code, b.status, m.role,
                      m.member_number, m.created_at
               FROM impex_buyer_membership m
               JOIN impex_buyer_business b ON b.id = m.business_id
               WHERE m.actor_id = %s AND m.status = 'active'
                 AND m.deleted_at IS NULL AND b.status = 'active'
                 AND b.deleted_at IS NULL
               ORDER BY b.name, b.id""",
            [session["id"]],
        )
        rows = cursor.fetchall()
    return JsonResponse({"businesses": [
        {"id": row[0], "name": row[1], "country_code": row[2],
         "status": row[3], "role": row[4], "member_number": row[5],
         "joined_at": row[6].isoformat()}
        for row in rows
    ]})


@require_GET
def business_permissions(request, business_id):
    session = current_session(request)
    if not session:
        return _error("Authentication required.", 401)
    membership = resolve_business_membership(session["id"], business_id)
    if not membership:
        # Do not disclose whether a business exists to non-members.
        return _error("Business not found.", 404)
    role = membership["role"]
    return JsonResponse({
        "business": {"id": membership["business_id"],
                     "name": membership["business_name"]},
        "membership": {"role": role},
        "permissions": list(permissions_for_role(role)),
    })


@require_GET
def business_members(request, business_id):
    session = current_session(request)
    if not session:
        return _error("Authentication required.", 401)
    membership = resolve_business_membership(session["id"], business_id)
    if not membership:
        return _error("Business not found.", 404)
    if "business.members.read" not in ROLE_PERMISSIONS[membership["role"]]:
        return _error("Business member-list permission denied.", 403)
    from django.db import connection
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
        {"membership_id": row[0], "user_id": row[1], "email": row[2],
         "first_name": row[3], "last_name": row[4], "role": row[5],
         "member_number": row[6], "joined_at": row[7].isoformat()}
        for row in rows
    ]})
