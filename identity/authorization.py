from __future__ import annotations

from django.db import connection


# Permission grants are server-owned. Never accept a role or permission from a
# request body, query parameter, or client-side business selector.
ROLE_PERMISSIONS = {
    "owner": frozenset({
        "business.read", "business.profile.manage", "business.members.read",
        "business.members.manage", "business.invitations.manage",
        "procurement.read", "procurement.manage", "finance.read",
        "finance.manage", "supplier_catalog.read", "supplier_catalog.manage",
    }),
    "procurement_manager": frozenset({
        "business.read", "business.members.read", "business.invitations.manage",
        "procurement.read", "procurement.manage", "supplier_catalog.read",
        "supplier_catalog.manage",
    }),
    "buyer": frozenset({"business.read", "procurement.read", "procurement.manage"}),
    "finance": frozenset({"business.read", "finance.read", "finance.manage"}),
    "viewer": frozenset({"business.read", "procurement.read", "supplier_catalog.read"}),
}

ROLE_NAMES = frozenset(ROLE_PERMISSIONS)


def resolve_business_membership(actor_id: str, business_id: str, *, lock_business: bool = False):
    """Return (business_id, business_name, business_status, role) or None.

    Membership status is checked on every call so revocation takes effect on
    the next request, regardless of the user's still-valid login session.
    """
    lock = " FOR UPDATE" if lock_business else ""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id, name, status FROM impex_buyer_business "
            "WHERE id = %s AND deleted_at IS NULL" + lock,
            [business_id],
        )
        business = cursor.fetchone()
        if not business or business[2] != "active":
            return None
        cursor.execute(
            """SELECT role FROM impex_buyer_membership
               WHERE business_id = %s AND actor_id = %s
                 AND status = 'active' AND deleted_at IS NULL
               ORDER BY created_at, id LIMIT 1""",
            [business_id, actor_id],
        )
        membership = cursor.fetchone()
    if not membership or membership[0] not in ROLE_PERMISSIONS:
        return None
    return {
        "business_id": business[0],
        "business_name": business[1],
        "business_status": business[2],
        "role": membership[0],
    }


def permissions_for_role(role: str) -> tuple[str, ...]:
    """Fail closed for unknown or missing roles."""
    grants = ROLE_PERMISSIONS.get(role)
    return tuple(sorted(grants)) if grants is not None else ()


def has_business_permission(actor_id: str, business_id: str, permission: str) -> bool:
    membership = resolve_business_membership(actor_id, business_id)
    return bool(membership and permission in ROLE_PERMISSIONS[membership["role"]])
