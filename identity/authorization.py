from __future__ import annotations

from django.db import connection
from django.http import JsonResponse

ROLE_PERMISSIONS = {
    "owner": {
        "business.read", "members.read", "members.manage",
        "invitations.create", "invitations.revoke",
        "procurement.read", "procurement.write", "importer.lifecycle.manage",
        "finance.read", "finance.write", "business.settings.manage", "supplier.manage",
    },
    "procurement_manager": {
        "business.read", "members.read", "invitations.create", "invitations.revoke",
        "procurement.read", "procurement.write", "supplier.manage",
    },
    "buyer": {"business.read", "members.read", "procurement.read", "procurement.write"},
    "finance": {"business.read", "members.read", "finance.read", "finance.write"},
    "viewer": {"business.read", "members.read", "procurement.read", "finance.read"},
}


def resolve_business_access(actor, business_id, permission=None, lock=False):
    """Resolve business authority exclusively from the authenticated actor's active membership."""
    if not actor or not business_id:
        return None, 404
    suffix = " FOR UPDATE OF m, b" if lock else ""
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT b.id, b.name, b.legal_name, b.country_code, b.status, m.id, m.role, m.member_number
               FROM impex_buyer_business b
               JOIN impex_buyer_membership m ON m.business_id = b.id
               WHERE b.id = %s AND b.status = 'active' AND b.deleted_at IS NULL
                 AND m.actor_id = %s AND m.status = 'active' AND m.deleted_at IS NULL"""
            + suffix,
            [business_id, actor["id"]],
        )
        row = cursor.fetchone()
    if not row:
        return None, 404
    permissions = ROLE_PERMISSIONS.get(row[6], set())
    context = {
        "business_id": row[0], "business_name": row[1], "legal_name": row[2],
        "country_code": row[3], "business_status": row[4], "membership_id": row[5],
        "role": row[6], "member_number": row[7], "permissions": sorted(permissions),
    }
    if permission and permission not in permissions:
        return context, 403
    return context, 200


def authorize_request(request, business_id, permission=None, lock=False):
    from .security import current_session
    actor = current_session(request)
    if not actor:
        return None, JsonResponse({"detail": "Authentication required."}, status=401)
    context, status = resolve_business_access(actor, business_id, permission, lock)
    if status == 404:
        return None, JsonResponse({"detail": "Business not found or access denied."}, status=404)
    if status == 403:
        return None, JsonResponse({"detail": "You do not have permission to perform this action."}, status=403)
    context["actor"] = actor
    return context, None
