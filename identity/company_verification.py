from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, JsonResponse
from django.db import connection, transaction
from django.views.decorators.http import require_GET, require_POST

from .security import current_session, audit_event, enforce_rate_limit, RateLimitExceeded
from .authorization import ROLE_PERMISSIONS

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
ALLOWED_DOCUMENT_TYPES = {
    "registration_certificate", "tax_certificate", "proof_of_address",
    "identity_document", "other",
}


def _error(message, status):
    return JsonResponse({"detail": message}, status=status)


def _private_storage():
    root = os.getenv("IMPEX_PRIVATE_DOCUMENT_ROOT", "").strip()
    if not root:
        raise RuntimeError("Private document storage is not configured.")
    if not Path(root).expanduser().is_absolute():
        raise RuntimeError("Private document storage path must be absolute.")
    path = Path(root).expanduser().resolve()
    if path == Path("/") or path == Path(settings.BASE_DIR).resolve() or Path(settings.BASE_DIR).resolve() in path.parents:
        raise RuntimeError("Private document storage must be outside the application directory.")
    return FileSystemStorage(location=str(path), base_url=None)


def _business_role(business_id, actor_id, lock=False):
    suffix = " FOR UPDATE OF b, m" if lock else ""
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT b.id, b.name, b.status, b.verification_status, m.role
               FROM impex_buyer_business b
               JOIN impex_buyer_membership m ON m.business_id = b.id
               WHERE b.id = %s AND b.deleted_at IS NULL
                 AND m.actor_id = %s AND m.status = 'active' AND m.deleted_at IS NULL"""
            + suffix,
            [business_id, actor_id],
        )
        return cursor.fetchone()


def _is_reviewer(actor_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT role FROM impex_platform_reviewer
               WHERE user_id = %s AND revoked_at IS NULL""",
            [actor_id],
        )
        row = cursor.fetchone()
    return row[0] if row else None


@require_POST
def create_business(request):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    try:
        enforce_rate_limit("business-create", request, limit=10, window_seconds=3600)
    except RateLimitExceeded as exc:
        response = _error("Too many business creation attempts. Please try again later.", 429)
        response["Retry-After"] = str(exc.retry_after)
        return response
    if request.content_type != "application/json" or len(request.body) > 16384:
        return _error("A JSON request body is required.", 400)
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("Request body must be valid JSON.", 400)
    if not isinstance(data, dict):
        return _error("JSON body must be an object.", 400)
    name = data.get("name")
    country = data.get("country_code")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 200:
        return _error("A valid company name is required.", 400)
    if not isinstance(country, str) or len(country.strip()) != 2 or not country.strip().isalpha():
        return _error("country_code must be a two-letter ISO country code.", 400)
    fields = {
        "legal_name": 250, "registration_number": 100, "tax_identifier": 100,
        "business_type": 80, "address_line1": 250, "address_line2": 250,
        "city": 100, "postal_code": 30, "website": 300, "contact_phone": 40,
    }
    values = {}
    for key, limit in fields.items():
        value = data.get(key)
        if value is not None and (not isinstance(value, str) or len(value.strip()) > limit):
            return _error(f"{key} must be a string of at most {limit} characters.", 400)
        values[key] = value.strip() if isinstance(value, str) and value.strip() else None
    business_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_buyer_business
                   (id,name,legal_name,country_code,status,created_by_actor_id,
                    registration_number,tax_identifier,business_type,address_line1,
                    address_line2,city,postal_code,website,contact_phone,verification_status)
                   VALUES (%s,%s,%s,%s,'active',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'not_submitted')""",
                [business_id, name.strip(), values["legal_name"], country.strip().upper(),
                 actor["id"], values["registration_number"], values["tax_identifier"],
                 values["business_type"], values["address_line1"], values["address_line2"],
                 values["city"], values["postal_code"], values["website"], values["contact_phone"]],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_member_counter (business_id,last_number)
                   VALUES (%s,1)""", [business_id],
            )
            cursor.execute(
                """INSERT INTO impex_buyer_membership
                   (id,business_id,actor_id,role,status,member_number)
                   VALUES (%s,%s,%s,'owner','active','MEM-000001')""",
                [membership_id, business_id, actor["id"]],
            )
    with connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO impex_audit_event
               (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
               VALUES (%s,%s,%s,'business.created','business',%s,%s,%s::jsonb)""",
            [str(uuid.uuid4()),actor["id"],business_id,business_id,
             request.META.get("REMOTE_ADDR"),json.dumps({"verification_status":"not_submitted"})],
        )
    return JsonResponse({
        "business": {"id": business_id, "name": name.strip(),
                     "legal_name": values["legal_name"], "country_code": country.strip().upper(),
                     "status": "active", "verification_status": "not_submitted"},
        "membership": {"id": membership_id, "role": "owner", "member_number": "MEM-000001"},
        "permissions": sorted(ROLE_PERMISSIONS["owner"]),
    }, status=201)



@require_POST
def update_company_profile(request, business_id):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    if request.content_type != "application/json" or len(request.body) > 16384:
        return _error("A JSON request body is required.", 400)
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("Request body must be valid JSON.", 400)
    if not isinstance(data, dict) or not data:
        return _error("At least one company profile field is required.", 400)
    row = _business_role(business_id, actor["id"])
    if not row or row[4] != "owner":
        return _error("Only a business owner can update the company profile.", 403 if row else 404)
    if row[3] not in {"not_submitted", "needs_information", "rejected"}:
        return _error("The company profile is locked during or after verification.", 409)
    limits = {
        "name": 200, "legal_name": 250, "registration_number": 100,
        "tax_identifier": 100, "business_type": 80, "address_line1": 250,
        "address_line2": 250, "city": 100, "postal_code": 30,
        "website": 300, "contact_phone": 40,
    }
    values = {}
    for field, limit in limits.items():
        if field not in data:
            continue
        value = data[field]
        if value is not None and (not isinstance(value, str) or len(value.strip()) > limit):
            return _error(f"{field} must be a string of at most {limit} characters.", 400)
        if field == "name" and (not isinstance(value, str) or not value.strip()):
            return _error("Company name cannot be empty.", 400)
        values[field] = value.strip() if isinstance(value, str) and value.strip() else None
    if "country_code" in data:
        country = data["country_code"]
        if not isinstance(country, str) or len(country.strip()) != 2 or not country.strip().isalpha():
            return _error("country_code must be a two-letter ISO country code.", 400)
        values["country_code"] = country.strip().upper()
    if not values:
        return _error("No supported company profile fields were supplied.", 400)
    assignments = ", ".join(f"{field}=%s" for field in values)
    with connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE impex_buyer_business SET {assignments}, updated_at=now() WHERE id=%s",
            [*values.values(), business_id],
        )
    audit_event(actor["id"], "business.profile_updated", "business", business_id, request)
    return JsonResponse({"detail": "Company profile updated.", "updated_fields": sorted(values)})

@require_GET
def company_verification_status(request, business_id):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    row = _business_role(business_id, actor["id"])
    reviewer_role = _is_reviewer(actor["id"])
    if not row and not reviewer_role:
        return _error("Business not found or access denied.", 404)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id, name, legal_name, country_code, registration_number,
                      tax_identifier, business_type, address_line1, address_line2,
                      city, postal_code, website, contact_phone, status,
                      verification_status, verification_submitted_at,
                      verification_reviewed_at, verification_decision_note
               FROM impex_buyer_business WHERE id=%s AND deleted_at IS NULL""",
            [business_id],
        )
        company = cursor.fetchone()
        if not company:
            return _error("Business not found.", 404)
        cursor.execute(
            """SELECT id, document_type, original_filename, byte_size, review_status,
                      reviewer_note, uploaded_at, reviewed_at
               FROM impex_business_document
               WHERE business_id=%s AND deleted_at IS NULL
               ORDER BY uploaded_at DESC""",
            [business_id],
        )
        docs = cursor.fetchall()
    return JsonResponse({
        "business": {"id": company[0], "name": company[1], "legal_name": company[2],
                     "country_code": company[3], "registration_number": company[4],
                     "tax_identifier": company[5], "business_type": company[6],
                     "address_line1": company[7], "address_line2": company[8],
                     "city": company[9], "postal_code": company[10], "website": company[11],
                     "contact_phone": company[12], "status": company[13],
                     "verification_status": company[14],
                     "submitted_at": company[15].isoformat() if company[15] else None,
                     "reviewed_at": company[16].isoformat() if company[16] else None,
                     "decision_note": company[17]},
        "documents": [
            {"id": d[0], "document_type": d[1], "filename": d[2], "size_bytes": d[3],
             "review_status": d[4], "reviewer_note": d[5],
             "uploaded_at": d[6].isoformat(), "reviewed_at": d[7].isoformat() if d[7] else None}
            for d in docs
        ],
    })


@require_POST
def upload_company_document(request, business_id):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    try:
        enforce_rate_limit("company-document-upload", request, limit=20, window_seconds=3600)
    except RateLimitExceeded as exc:
        response = _error("Too many uploads. Please try again later.", 429)
        response["Retry-After"] = str(exc.retry_after)
        return response
    row = _business_role(business_id, actor["id"])
    if not row or row[4] != "owner":
        return _error("Only a business owner can upload verification documents.", 403 if row else 404)
    if row[3] not in {"not_submitted", "needs_information", "rejected"}:
        return _error("Documents cannot be changed while verification is submitted, in review, or approved.", 409)
    uploaded = request.FILES.get("file")
    document_type = request.POST.get("document_type", "")
    if not uploaded or document_type not in ALLOWED_DOCUMENT_TYPES:
        return _error("A file and valid document_type are required.", 400)
    if uploaded.size <= 0 or uploaded.size > MAX_DOCUMENT_BYTES:
        return _error("Documents must be between 1 byte and 10 MB.", 400)
    original_name = Path((uploaded.name or "document").replace("\\", "/")).name[:255]
    original_name = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in original_name)[:255]
    head = uploaded.read(16)
    uploaded.seek(0)
    signatures = {
        "application/pdf": head.startswith(b"%PDF-"),
        "image/jpeg": head.startswith(b"\xff\xd8\xff"),
        "image/png": head.startswith(b"\x89PNG\r\n\x1a\n"),
    }
    content_type = next((mime for mime, valid in signatures.items() if valid), None)
    if not content_type:
        return _error("Only valid PDF, JPEG, and PNG documents are accepted.", 400)
    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    storage_key = f"company-verification/{business_id}/{uuid.uuid4().hex}"
    try:
        storage = _private_storage()
        saved_key = storage.save(storage_key, uploaded)
    except (OSError, RuntimeError) as exc:
        return _error("Private document storage is unavailable.", 503)
    document_id = str(uuid.uuid4())
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_business_document
                   (id,business_id,uploaded_by_user_id,document_type,original_filename,
                    content_type,byte_size,sha256,storage_key)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [document_id,business_id,actor["id"],document_type,original_name,
                 content_type,uploaded.size,digest.hexdigest(),saved_key],
            )
        audit_event(actor["id"], "business.verification_document_uploaded", "business_document", document_id, request)
    except Exception:
        storage.delete(saved_key)
        raise
    return JsonResponse({"document": {"id": document_id, "document_type": document_type,
                                      "filename": original_name, "size_bytes": uploaded.size,
                                      "review_status": "pending"}}, status=201)


@require_GET
def download_company_document(request, business_id, document_id):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    reviewer_role = _is_reviewer(actor["id"])
    membership = _business_role(business_id, actor["id"])
    if not reviewer_role and (not membership or membership[4] != "owner"):
        return _error("Document access denied.", 403 if membership else 404)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT storage_key, original_filename, content_type
               FROM impex_business_document
               WHERE id=%s AND business_id=%s AND deleted_at IS NULL""",
            [document_id,business_id],
        )
        row = cursor.fetchone()
    if not row:
        return _error("Document not found.", 404)
    try:
        file_obj = _private_storage().open(row[0], "rb")
    except (OSError, RuntimeError):
        return _error("Document storage is unavailable.", 503)
    response = FileResponse(file_obj, content_type=row[2])
    safe_name = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in row[1])[:255]
    response["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
def submit_company_verification(request, business_id):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    with transaction.atomic():
        row = _business_role(business_id, actor["id"], lock=True)
        if not row or row[4] != "owner":
            return _error("Only a business owner can submit verification.", 403 if row else 404)
        if row[3] not in {"not_submitted", "needs_information", "rejected"}:
            return _error("This company cannot be submitted in its current verification state.", 409)
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT count(*) FILTER (WHERE document_type='registration_certificate')
                   FROM impex_business_document
                   WHERE business_id=%s AND deleted_at IS NULL
                     AND review_status IN ('pending','accepted')""",
                [business_id],
            )
            if cursor.fetchone()[0] < 1:
                return _error("Upload a company registration certificate before submitting.", 400)
            cursor.execute(
                """UPDATE impex_buyer_business
                   SET verification_status='submitted', verification_submitted_at=now(),
                       verification_reviewed_at=NULL, verification_reviewer_id=NULL,
                       verification_decision_note=NULL, updated_at=now()
                   WHERE id=%s""",
                [business_id],
            )
    audit_event(actor["id"], "business.verification_submitted", "business", business_id, request)
    return JsonResponse({"detail": "Company submitted for manual verification.", "verification_status": "submitted"})


@require_GET
def reviewer_queue(request):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    reviewer_role = _is_reviewer(actor["id"])
    if not reviewer_role:
        return _error("Platform reviewer permission required.", 403)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id,name,legal_name,country_code,registration_number,city,
                      verification_status,verification_submitted_at
               FROM impex_buyer_business
               WHERE verification_status IN ('submitted','in_review')
                 AND deleted_at IS NULL
               ORDER BY verification_submitted_at ASC NULLS LAST,id"""
        )
        rows = cursor.fetchall()
    return JsonResponse({"applications": [
        {"business_id":r[0],"name":r[1],"legal_name":r[2],"country_code":r[3],
         "registration_number":r[4],"city":r[5],"verification_status":r[6],
         "submitted_at":r[7].isoformat() if r[7] else None}
        for r in rows
    ]})


@require_POST
def review_company(request, business_id):
    actor = current_session(request)
    if not actor:
        return _error("Authentication required.", 401)
    reviewer_role = _is_reviewer(actor["id"])
    if not reviewer_role:
        return _error("Platform reviewer permission required.", 403)
    if request.content_type != "application/json" or len(request.body) > 8192:
        return _error("A JSON request body is required.", 400)
    try:
        data = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("Request body must be valid JSON.", 400)
    if not isinstance(data, dict):
        return _error("JSON body must be an object.", 400)
    decision = data.get("decision")
    note = data.get("note", "")
    if decision not in {"in_review","needs_information","approved","rejected"}:
        return _error("Invalid verification decision.", 400)
    if not isinstance(note, str) or len(note.strip()) > 2000:
        return _error("Review note must be at most 2000 characters.", 400)
    if decision in {"needs_information","rejected"} and not note.strip():
        return _error("A reason is required for this decision.", 400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT verification_status, verification_reviewer_id FROM impex_buyer_business
                   WHERE id=%s AND deleted_at IS NULL FOR UPDATE""",
                [business_id],
            )
            row = cursor.fetchone()
            if not row:
                return _error("Company not found.", 404)
            if row[0] not in {"submitted","in_review"}:
                return _error("Company is not awaiting review.", 409)
            if row[0] == "in_review" and row[1] != actor["id"] and reviewer_role != "senior_reviewer":
                return _error("This application is assigned to another reviewer.", 409)
            cursor.execute(
                "SELECT 1 FROM impex_buyer_membership WHERE business_id=%s AND actor_id=%s AND status='active' AND deleted_at IS NULL",
                [business_id,actor["id"]],
            )
            if cursor.fetchone():
                return _error("Reviewers cannot decide applications for businesses they belong to.", 403)
            cursor.execute(
                """UPDATE impex_buyer_business
                   SET verification_status=%s, verification_reviewed_at=CASE
                         WHEN %s IN ('approved','rejected','needs_information') THEN now()
                         ELSE verification_reviewed_at END,
                       verification_reviewer_id=%s,
                       verification_decision_note=%s,
                       status=CASE WHEN %s='approved' THEN 'active' ELSE status END,
                       updated_at=now()
                   WHERE id=%s""",
                [decision,decision,actor["id"],note.strip() or None,decision,business_id],
            )
            if decision in {"approved","rejected"}:
                cursor.execute(
                    """UPDATE impex_business_document
                       SET review_status=%s, reviewer_note=%s,
                           reviewed_by_user_id=%s, reviewed_at=now()
                       WHERE business_id=%s AND deleted_at IS NULL AND review_status='pending'""",
                    ["accepted" if decision == "approved" else "rejected",
                     note.strip() or None,actor["id"],business_id],
                )
    audit_event(actor["id"], f"business.verification_{decision}", "business", business_id, request)
    return JsonResponse({"detail": "Verification decision recorded.", "verification_status": decision})
