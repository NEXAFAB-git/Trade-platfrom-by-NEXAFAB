from __future__ import annotations

import json
import uuid

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _json_value


CONTACT_FIELDS = {
    "full_name": 160,
    "job_title": 120,
    "department": 120,
    "email": 254,
    "phone": 40,
    "notes": 2000,
    "status": 8,
}


def _contact(row):
    return {
        "id": row[0], "full_name": row[1], "job_title": row[2],
        "department": row[3], "email": row[4], "phone": row[5],
        "notes": row[6], "status": row[7],
        "created_at": row[8].isoformat(), "updated_at": row[9].isoformat(),
        "role_assignments": _json_value(row[10]) or [],
    }


CONTACT_SELECT = """
SELECT c.id,c.full_name,c.job_title,c.department,c.email,c.phone,c.notes,
       c.status,c.created_at,c.updated_at,
       COALESCE((
         SELECT jsonb_agg(jsonb_build_object(
           'role',a.business_role,'responsibility',a.responsibility,
           'visibility',a.visibility,'is_primary',a.is_primary,'status',a.status
         ) ORDER BY a.business_role)
         FROM impex_business_contact_assignment a
         WHERE a.contact_id=c.id AND a.business_id=c.business_id
       ),'[]'::jsonb)
FROM impex_business_contact c
"""


def _validate_contact(data, partial=False):
    values = {}
    allowed = set(CONTACT_FIELDS) if not partial else set(CONTACT_FIELDS)
    if set(data) - allowed:
        return None, "Unsupported contact fields supplied."
    for field, limit in CONTACT_FIELDS.items():
        if field not in data:
            continue
        value = data[field]
        if field == "full_name":
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
                return None, "full_name is required and must be at most 160 characters."
            values[field] = value.strip()
        elif field == "status":
            if not isinstance(value, str) or value not in {"active", "inactive"}:
                return None, "status must be active or inactive."
            values[field] = value
        elif value is not None:
            if not isinstance(value, str) or len(value.strip()) > limit:
                return None, f"{field} must be a string of at most {limit} characters or null."
            cleaned = value.strip() or None
            if field == "email" and cleaned and ("@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@")):
                return None, "email must be a valid email address."
            values[field] = cleaned
        else:
            values[field] = None
    if not partial and not (values.get("email") or values.get("phone")):
        return None, "At least one of email or phone is required."
    if partial and ("email" in values or "phone" in values):
        # The current row is checked by the caller after applying the patch.
        pass
    return values, None


@require_http_methods(["GET", "POST"])
def contact_collection(request, business_id):
    permission = "business.read" if request.method == "GET" else "supplier.manage"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    if request.method == "GET":
        is_manager = context["role"] in {"owner", "procurement_manager"}
        member_query = CONTACT_SELECT.replace(
            "WHERE a.contact_id=c.id AND a.business_id=c.business_id",
            "WHERE a.contact_id=c.id AND a.business_id=c.business_id AND (%s OR a.visibility<>'internal')",
        )
        member_query += """ WHERE c.business_id=%s
            AND (%s OR NOT EXISTS (
              SELECT 1 FROM impex_business_contact_assignment ai
              WHERE ai.contact_id=c.id AND ai.business_id=c.business_id
                AND ai.visibility='internal' AND ai.status='active'
            ) OR EXISTS (
              SELECT 1 FROM impex_business_contact_assignment ab
              WHERE ab.contact_id=c.id AND ab.business_id=c.business_id
                AND ab.visibility IN ('business','public') AND ab.status='active'
            ))
            ORDER BY c.full_name,c.id"""
        with connection.cursor() as cursor:
            cursor.execute(member_query, [is_manager,business_id,is_manager])
            rows = cursor.fetchall()
        return JsonResponse({"contacts": [_contact(row) for row in rows]})

    data, error = _json_body(request, 8192)
    if error:
        return error
    values, validation_error = _validate_contact(data)
    if validation_error:
        return JsonResponse({"detail": validation_error}, status=400)
    contact_id = str(uuid.uuid4())
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_business_contact
                   (id,business_id,full_name,job_title,department,email,phone,notes,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [contact_id,business_id,values["full_name"],values.get("job_title"),
                 values.get("department"),values.get("email"),values.get("phone"),values.get("notes"),values.get("status","active")],
            )
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'business.contact_created','business_contact',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,contact_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"fields":sorted(values)})],
            )
            cursor.execute(CONTACT_SELECT + " WHERE c.id=%s AND c.business_id=%s", [contact_id,business_id])
            row = cursor.fetchone()
    return JsonResponse({"contact": _contact(row)}, status=201)


@require_http_methods(["PATCH"])
def contact_detail(request, business_id, contact_id):
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    data, error = _json_body(request, 8192)
    if error:
        return error
    if not data:
        return JsonResponse({"detail": "At least one contact field is required."}, status=400)
    values, validation_error = _validate_contact(data, partial=True)
    if validation_error:
        return JsonResponse({"detail": validation_error}, status=400)
    if not values:
        return JsonResponse({"detail": "No supported contact fields supplied."}, status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT email,phone,status FROM impex_business_contact WHERE id=%s AND business_id=%s FOR UPDATE",
                [contact_id,business_id],
            )
            current = cursor.fetchone()
            if not current:
                return JsonResponse({"detail": "Contact not found."}, status=404)
            email = values.get("email", current[0])
            phone = values.get("phone", current[1])
            if values.get("status", current[2]) == "active" and not (email or phone):
                return JsonResponse({"detail": "An active contact must have an email address or phone number."}, status=400)
            assignments = ",".join(f"{field}=%s" for field in values)
            cursor.execute(
                f"UPDATE impex_business_contact SET {assignments},updated_at=now() WHERE id=%s AND business_id=%s",
                [*values.values(),contact_id,business_id],
            )
            if values.get("status") == "inactive":
                cursor.execute(
                    """UPDATE impex_business_contact_assignment
                       SET status='inactive',updated_at=now()
                       WHERE business_id=%s AND contact_id=%s AND status='active'""",
                    [business_id,contact_id],
                )
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'business.contact_updated','business_contact',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,contact_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"updated_fields":sorted(values)})],
            )
            cursor.execute(CONTACT_SELECT + " WHERE c.id=%s AND c.business_id=%s", [contact_id,business_id])
            row = cursor.fetchone()
    return JsonResponse({"contact": _contact(row)})


@require_http_methods(["PUT", "DELETE"])
def contact_role_assignment(request, business_id, contact_id, business_role):
    if business_role not in {"importer", "exporter"}:
        return JsonResponse({"detail": "business_role must be importer or exporter."}, status=400)
    context, error = authorize_request(request, business_id, "supplier.manage")
    if error:
        return error
    if request.method == "DELETE":
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE impex_business_contact_assignment
                       SET status='inactive',updated_at=now()
                       WHERE business_id=%s AND contact_id=%s AND business_role=%s AND status='active'
                       RETURNING id""",
                    [business_id,contact_id,business_role],
                )
                assignment = cursor.fetchone()
                if not assignment:
                    return JsonResponse({"detail": "Active contact assignment not found."}, status=404)
                cursor.execute(
                    """INSERT INTO impex_audit_event
                       (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                       VALUES (%s,%s,%s,'business.contact_role_unassigned','business_contact_assignment',%s,%s,%s::jsonb)""",
                    [str(uuid.uuid4()),context["actor"]["id"],business_id,assignment[0],
                     request.META.get("REMOTE_ADDR"),json.dumps({"business_role":business_role,"contact_id":contact_id})],
                )
        return JsonResponse({"detail": "Contact assignment deactivated."})

    data, error = _json_body(request, 4096)
    if error:
        return error
    if not data or set(data) - {"responsibility", "visibility", "is_primary", "status"}:
        return JsonResponse({"detail": "Only responsibility, visibility, is_primary and status are supported."}, status=400)
    responsibility = data.get("responsibility")
    visibility = data.get("visibility", "business")
    is_primary = data.get("is_primary", False)
    status = data.get("status", "active")
    if not isinstance(responsibility, str) or not responsibility.strip() or len(responsibility.strip()) > 120:
        return JsonResponse({"detail": "responsibility is required and must be at most 120 characters."}, status=400)
    if not isinstance(visibility, str) or visibility not in {"internal", "business", "public"}:
        return JsonResponse({"detail": "visibility must be internal, business or public."}, status=400)
    if not isinstance(is_primary, bool) or not isinstance(status, str) or status not in {"active", "inactive"}:
        return JsonResponse({"detail": "is_primary must be boolean and status must be active or inactive."}, status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM impex_buyer_business WHERE id=%s AND status='active' AND deleted_at IS NULL FOR UPDATE",
                [business_id],
            )
            if not cursor.fetchone():
                return JsonResponse({"detail": "Business not found."}, status=404)
            cursor.execute(
                "SELECT status FROM impex_business_contact WHERE id=%s AND business_id=%s FOR UPDATE",
                [contact_id,business_id],
            )
            contact = cursor.fetchone()
            if not contact:
                return JsonResponse({"detail": "Contact not found."}, status=404)
            if status == "active" and contact[0] != "active":
                return JsonResponse({"detail": "An inactive contact cannot receive an active role assignment."}, status=409)
            if business_role == "importer":
                cursor.execute("SELECT 1 FROM impex_importer_profile WHERE business_id=%s", [business_id])
            else:
                cursor.execute(
                    "SELECT 1 FROM impex_supplier_profile WHERE business_id=%s AND supplier_type='exporter'",
                    [business_id],
                )
            if not cursor.fetchone():
                return JsonResponse({"detail": f"Configure the {business_role} profile before assigning contacts."}, status=409)
            if visibility == "public" and status == "active":
                cursor.execute(
                    """SELECT verification_status FROM impex_buyer_business
                       WHERE id=%s AND status='active' AND deleted_at IS NULL""", [business_id],
                )
                business = cursor.fetchone()
                if not business or business[0] != "approved":
                    return JsonResponse({"detail": "Company verification must be approved before publishing contact details."}, status=409)
            if is_primary and visibility == "public" and status == "active":
                cursor.execute(
                    """UPDATE impex_business_contact_assignment
                       SET is_primary=false,updated_at=now()
                       WHERE business_id=%s AND business_role=%s AND visibility='public'
                         AND status='active' AND is_primary=true AND contact_id<>%s""",
                    [business_id,business_role,contact_id],
                )
            assignment_id = str(uuid.uuid4())
            cursor.execute(
                """INSERT INTO impex_business_contact_assignment
                   (id,business_id,contact_id,business_role,responsibility,visibility,is_primary,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (business_id,contact_id,business_role) DO UPDATE SET
                     responsibility=EXCLUDED.responsibility,visibility=EXCLUDED.visibility,
                     is_primary=EXCLUDED.is_primary,status=EXCLUDED.status,updated_at=now()
                   RETURNING id""",
                [assignment_id,business_id,contact_id,business_role,responsibility.strip(),
                 visibility,is_primary,status],
            )
            saved_id = cursor.fetchone()[0]
            cursor.execute(
                """INSERT INTO impex_audit_event
                   (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
                   VALUES (%s,%s,%s,'business.contact_role_assigned','business_contact_assignment',%s,%s,%s::jsonb)""",
                [str(uuid.uuid4()),context["actor"]["id"],business_id,saved_id,
                 request.META.get("REMOTE_ADDR"),json.dumps({"business_role":business_role,
                 "visibility":visibility,"is_primary":is_primary,"status":status})],
            )
    return JsonResponse({"assignment_id": saved_id, "business_role": business_role,
                         "visibility": visibility, "is_primary": is_primary, "status": status})
