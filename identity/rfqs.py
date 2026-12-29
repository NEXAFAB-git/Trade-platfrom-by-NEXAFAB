from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction, IntegrityError
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page, _json_value


def _iso_date(value, field, nullable=False):
    if value is None and nullable:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must use YYYY-MM-DD.")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must use YYYY-MM-DD.")
    return parsed


def _amount(value, field, *, positive=False):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or (positive and result <= 0):
            raise InvalidOperation
        if result > Decimal("999999999999.999999") or result != result.quantize(Decimal("0.000001")):
            raise InvalidOperation
        return result
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field} must be a valid {'positive ' if positive else ''}number.")


def _audit(request, actor_id, business_id, action, target_type, target_id, metadata):
    with connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO impex_audit_event
               (id,actor_user_id,business_id,action,target_type,target_id,ip_address,metadata)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
            [str(uuid.uuid4()), actor_id, business_id, action, target_type, target_id,
             request.META.get("REMOTE_ADDR"), json.dumps(metadata, sort_keys=True)],
        )


def _rfq(row, items):
    return {
        "id": row[0], "buyer_business_id": row[1], "destination_country": row[2],
        "requested_delivery_date": row[3].isoformat() if row[3] else None,
        "buyer_details": _json_value(row[4]), "status": row[5],
        "created_at": row[6].isoformat(), "updated_at": row[7].isoformat(),
        "items": items,
    }


def _rfq_items(cursor, rfq_id):
    cursor.execute(
        """SELECT i.id,i.product_id,p.name,i.quantity,i.unit,i.specifications
           FROM impex_rfq_item i JOIN impex_product p ON p.id=i.product_id
           WHERE i.rfq_id=%s ORDER BY i.id""", [rfq_id])
    return [{
        "id": r[0], "product_id": r[1], "product_name": r[2],
        "quantity": str(r[3]), "unit": r[4], "specifications": _json_value(r[5]),
    } for r in cursor.fetchall()]


@require_http_methods(["GET", "POST"])
def rfq_collection(request, business_id):
    permission = "procurement.read" if request.method == "GET" else "procurement.write"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    if request.method == "GET":
        page, size = _page(request)
        if page is None:
            return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
        status_filter = request.GET.get("status")
        clauses, params = ["buyer_business_id=%s"], [business_id]
        if status_filter:
            if status_filter not in {"open", "closed", "awarded", "cancelled"}:
                return JsonResponse({"detail": "Invalid RFQ status filter."}, status=400)
            clauses.append("status=%s")
            params.append(status_filter)
        where = " AND ".join(clauses)
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT count(*) FROM impex_rfq WHERE {where}", params)
            total = cursor.fetchone()[0]
            cursor.execute(
                f"""SELECT id,buyer_business_id,destination_country,requested_delivery_date,
                           buyer_details,status,created_at,updated_at
                    FROM impex_rfq WHERE {where} ORDER BY created_at DESC,id LIMIT %s OFFSET %s""",
                [*params, size, (page - 1) * size])
            rows = cursor.fetchall()
            results = [_rfq(r, _rfq_items(cursor, r[0])) for r in rows]
        return JsonResponse({"rfqs": results, "pagination": {"page": page, "page_size": size, "total": total}})

    data, error = _json_body(request, 65536)
    if error:
        return error
    destination = data.get("destination_country")
    if not isinstance(destination, str) or len(destination.strip()) != 2 or not destination.strip().isalpha():
        return JsonResponse({"detail": "destination_country must be a two-letter country code."}, status=400)
    try:
        delivery = _iso_date(data.get("requested_delivery_date"), "requested_delivery_date", nullable=True)
    except ValueError as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    details = data.get("buyer_details", {})
    items = data.get("items")
    suppliers = data.get("supplier_business_ids")
    if not isinstance(details, dict) or len(json.dumps(details)) > 12000:
        return JsonResponse({"detail": "buyer_details must be a JSON object of at most 12 KB."}, status=400)
    if not isinstance(items, list) or not 1 <= len(items) <= 50:
        return JsonResponse({"detail": "An RFQ must contain between 1 and 50 items."}, status=400)
    if not isinstance(suppliers, list) or not 1 <= len(suppliers) <= 100 or any(not isinstance(v, str) for v in suppliers):
        return JsonResponse({"detail": "supplier_business_ids must contain 1 to 100 business IDs."}, status=400)
    suppliers = sorted(set(suppliers))
    if business_id in suppliers or len(suppliers) != len(data["supplier_business_ids"]):
        return JsonResponse({"detail": "Supplier IDs must be unique and cannot include the buyer."}, status=400)
    normalized = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("product_id"), str):
            return JsonResponse({"detail": "Each RFQ item requires product_id, quantity, and unit."}, status=400)
        unit = item.get("unit")
        if not isinstance(unit, str) or not unit.strip() or len(unit.strip()) > 32:
            return JsonResponse({"detail": "Each RFQ item unit must be 1 to 32 characters."}, status=400)
        try:
            quantity = _amount(item.get("quantity"), "quantity", positive=True)
        except ValueError as exc:
            return JsonResponse({"detail": str(exc)}, status=400)
        specs = item.get("specifications", {})
        if not isinstance(specs, dict) or len(json.dumps(specs)) > 8000:
            return JsonResponse({"detail": "Item specifications must be a JSON object of at most 8 KB."}, status=400)
        normalized.append((item["product_id"], quantity, unit.strip(), json.dumps(specs)))
    rfq_id = str(uuid.uuid4())
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM impex_business_trade_role WHERE business_id=%s AND role='importer' AND status='active'",
                    [business_id])
                if not cursor.fetchone():
                    return JsonResponse({"detail": "An active importer business profile is required to create RFQs."}, status=409)
                cursor.execute(
                    "SELECT id FROM impex_buyer_business WHERE id=ANY(%s) AND status='active' AND deleted_at IS NULL",
                    [suppliers])
                if len(cursor.fetchall()) != len(suppliers):
                    return JsonResponse({"detail": "Every invited supplier must be an active business."}, status=400)
                cursor.execute(
                    """SELECT b.id FROM impex_buyer_business b
                       JOIN impex_supplier_profile s ON s.business_id=b.id
                       JOIN impex_business_trade_role r ON r.business_id=b.id AND r.role='supplier' AND r.status='active'
                       WHERE b.id=ANY(%s) AND b.verification_status='approved'
                         AND s.publication_status='published'""", [suppliers])
                if len(cursor.fetchall()) != len(suppliers):
                    return JsonResponse({"detail": "Every invited supplier must have an approved, published supplier profile."}, status=409)
                product_ids = sorted({v[0] for v in normalized})
                cursor.execute("SELECT id FROM impex_product WHERE id=ANY(%s) AND is_active=true", [product_ids])
                if len(cursor.fetchall()) != len(product_ids):
                    return JsonResponse({"detail": "Every RFQ product must exist and be active in the catalog."}, status=400)
                cursor.execute(
                    """INSERT INTO impex_rfq
                       (id,buyer_business_id,destination_country,requested_delivery_date,buyer_details,status)
                       VALUES (%s,%s,%s,%s,%s::jsonb,'open')""",
                    [rfq_id, business_id, destination.strip().upper(), delivery, json.dumps(details)])
                for product_id, quantity, unit, specs in normalized:
                    cursor.execute(
                        """INSERT INTO impex_rfq_item (id,rfq_id,product_id,quantity,unit,specifications)
                           VALUES (%s,%s,%s,%s,%s,%s::jsonb)""",
                        [str(uuid.uuid4()), rfq_id, product_id, quantity, unit, specs])
                for supplier_id in suppliers:
                    cursor.execute(
                        "INSERT INTO impex_rfq_invitation (rfq_id,supplier_business_id) VALUES (%s,%s)",
                        [rfq_id, supplier_id])
                _audit(request, context["actor"]["id"], business_id, "procurement.rfq_created",
                       "rfq", rfq_id, {"item_count": len(normalized), "invited_supplier_count": len(suppliers)})
                cursor.execute(
                    """SELECT id,buyer_business_id,destination_country,requested_delivery_date,
                              buyer_details,status,created_at,updated_at FROM impex_rfq WHERE id=%s""", [rfq_id])
                row = cursor.fetchone()
                result = _rfq(row, _rfq_items(cursor, rfq_id))
    except IntegrityError:
        return JsonResponse({"detail": "RFQ could not be created due to a conflicting record."}, status=409)
    return JsonResponse({"rfq": result}, status=201)


@require_http_methods(["GET", "PATCH"])
def rfq_detail(request, business_id, rfq_id):
    permission = "procurement.read" if request.method == "GET" else "procurement.write"
    context, error = authorize_request(request, business_id, permission)
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT id,buyer_business_id,destination_country,requested_delivery_date,
                      buyer_details,status,created_at,updated_at
               FROM impex_rfq WHERE id=%s AND buyer_business_id=%s""", [rfq_id, business_id])
        row = cursor.fetchone()
        if not row:
            return JsonResponse({"detail": "RFQ not found."}, status=404)
        if request.method == "GET":
            return JsonResponse({"rfq": _rfq(row, _rfq_items(cursor, rfq_id))})
    data, error = _json_body(request, 4096)
    if error:
        return error
    status = data.get("status")
    if status not in {"closed", "cancelled"}:
        return JsonResponse({"detail": "Only open RFQs may be closed or cancelled through this endpoint."}, status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT status FROM impex_rfq WHERE id=%s AND buyer_business_id=%s FOR UPDATE", [rfq_id,business_id])
            current = cursor.fetchone()
            if not current:
                return JsonResponse({"detail": "RFQ not found."}, status=404)
            if current[0] != "open":
                return JsonResponse({"detail": "Only open RFQs can be closed or cancelled."}, status=409)
            cursor.execute("UPDATE impex_rfq SET status=%s,updated_at=now() WHERE id=%s", [status,rfq_id])
            _audit(request, context["actor"]["id"], business_id, "procurement.rfq_status_changed",
                   "rfq", rfq_id, {"status": status})
    return JsonResponse({"id": rfq_id, "status": status})


@require_http_methods(["GET"])
def supplier_rfq_invitations(request, business_id):
    context, error = authorize_request(request, business_id, "procurement.read")
    if error:
        return error
    page, size = _page(request)
    if page is None:
        return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT count(*) FROM impex_rfq_invitation i JOIN impex_rfq r ON r.id=i.rfq_id
               WHERE i.supplier_business_id=%s AND i.response_status IN ('invited','responded')
                 AND r.status='open'""", [business_id])
        total = cursor.fetchone()[0]
        cursor.execute(
            """SELECT r.id,r.buyer_business_id,b.name,r.destination_country,r.requested_delivery_date,
                      i.response_status,i.invited_at
               FROM impex_rfq_invitation i JOIN impex_rfq r ON r.id=i.rfq_id
               JOIN impex_buyer_business b ON b.id=r.buyer_business_id
               WHERE i.supplier_business_id=%s AND i.response_status IN ('invited','responded')
                 AND r.status='open' ORDER BY i.invited_at DESC,r.id LIMIT %s OFFSET %s""",
            [business_id,size,(page-1)*size])
        rows=cursor.fetchall()
    return JsonResponse({"invitations":[{
        "rfq_id":r[0],"buyer_business_id":r[1],"buyer_name":r[2],"destination_country":r[3].strip(),
        "requested_delivery_date":r[4].isoformat() if r[4] else None,
        "response_status":r[5],"invited_at":r[6].isoformat()
    } for r in rows],"pagination":{"page":page,"page_size":size,"total":total}})


@require_http_methods(["GET"])
def supplier_rfq_detail(request, business_id, rfq_id):
    context, error = authorize_request(request, business_id, "procurement.read")
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT r.id,r.buyer_business_id,b.name,b.country_code,r.destination_country,
                      r.requested_delivery_date,r.buyer_details,r.status,r.created_at,r.updated_at,
                      i.response_status
               FROM impex_rfq_invitation i
               JOIN impex_rfq r ON r.id=i.rfq_id
               JOIN impex_buyer_business b ON b.id=r.buyer_business_id
               WHERE i.rfq_id=%s AND i.supplier_business_id=%s
                 AND i.response_status IN ('invited','responded')""",
            [rfq_id,business_id])
        row=cursor.fetchone()
        if not row:
            return JsonResponse({"detail":"RFQ invitation not found."},status=404)
        items=_rfq_items(cursor,rfq_id)
    return JsonResponse({"rfq":{
        "id":row[0],"buyer_business_id":row[1],"buyer_name":row[2],"buyer_country":row[3],
        "destination_country":row[4],"requested_delivery_date":row[5].isoformat() if row[5] else None,
        "buyer_details":_json_value(row[6]),"status":row[7],"created_at":row[8].isoformat(),
        "updated_at":row[9].isoformat(),"invitation_status":row[10],"items":items
    }})


@require_http_methods(["POST"])
def respond_to_rfq_invitation(request, business_id, rfq_id):
    context, error = authorize_request(request, business_id, "procurement.write")
    if error:
        return error
    data, error = _json_body(request, 2048)
    if error:
        return error
    action = data.get("action")
    if action not in {"decline"}:
        return JsonResponse({"detail": "Supported invitation action is decline."}, status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE impex_rfq_invitation i SET response_status='declined',responded_at=now()
                   FROM impex_rfq r WHERE i.rfq_id=%s AND i.supplier_business_id=%s
                     AND i.rfq_id=r.id AND i.response_status='invited' AND r.status='open'
                   RETURNING i.rfq_id""", [rfq_id,business_id])
            if not cursor.fetchone():
                return JsonResponse({"detail": "Open RFQ invitation not found."}, status=404)
            _audit(request, context["actor"]["id"], business_id, "procurement.rfq_invitation_declined",
                   "rfq", rfq_id, {})
    return JsonResponse({"rfq_id":rfq_id,"response_status":"declined"})



@require_http_methods(["POST"])
def accept_rfq_quote(request, business_id, rfq_id, quote_id):
    context, error = authorize_request(request, business_id, "procurement.write")
    if error:
        return error
    data, error = _json_body(request, 2048)
    if error:
        return error
    if data:
        return JsonResponse({"detail":"Quote acceptance does not accept additional request fields."},status=400)
    group_id=str(uuid.uuid4())
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT id,status,destination_country,requested_delivery_date
                   FROM impex_rfq WHERE id=%s AND buyer_business_id=%s FOR UPDATE""",
                [rfq_id,business_id])
            rfq=cursor.fetchone()
            if not rfq:
                return JsonResponse({"detail":"RFQ not found."},status=404)
            if rfq[1]!="open":
                return JsonResponse({"detail":"Only open RFQs can accept a quotation."},status=409)
            cursor.execute(
                """SELECT q.id,q.supplier_business_id,q.status,qi.rfq_item_id,ri.product_id,
                          p.name,qi.supplier_listing_id,l.sku,qi.offer_price_id,qi.currency,
                          qi.unit_price,qi.unit,qi.quantity,qi.validity_date,qi.delivery_terms,
                          qi.notes,l.saleor_variant_id,l.saleor_warehouse_id,
                          q.revision_number,q.supersedes_quote_id,q.revision_note
                   FROM impex_supplier_quote q
                   JOIN impex_supplier_quote_item qi ON qi.quote_id=q.id
                   JOIN impex_rfq_item ri ON ri.id=qi.rfq_item_id AND ri.rfq_id=q.rfq_id
                   JOIN impex_product p ON p.id=ri.product_id
                   JOIN impex_supplier_listing l ON l.id=qi.supplier_listing_id
                   WHERE q.id=%s AND q.rfq_id=%s AND q.status='submitted'
                   ORDER BY qi.rfq_item_id FOR UPDATE OF q""",
                [quote_id,rfq_id])
            lines=cursor.fetchall()
            if not lines:
                return JsonResponse({"detail":"Submitted quotation not found for this RFQ."},status=404)
            supplier_id=lines[0][1]
            if any(line[1]!=supplier_id for line in lines):
                return JsonResponse({"detail":"A quote cannot combine multiple supplier businesses."},status=409)
            cursor.execute("SELECT id FROM impex_rfq_item WHERE rfq_id=%s",[rfq_id])
            expected_items={r[0] for r in cursor.fetchall()}
            actual_items=[r[3] for r in lines]
            if len(actual_items)!=len(expected_items) or set(actual_items)!=expected_items:
                return JsonResponse({"detail":"Quotation no longer contains exactly one line for every RFQ item."},status=409)
            cursor.execute(
                """SELECT b.status,b.verification_status,s.publication_status,tr.status
                   FROM impex_buyer_business b
                   JOIN impex_supplier_profile s ON s.business_id=b.id
                   JOIN impex_business_trade_role tr ON tr.business_id=b.id AND tr.role='supplier'
                   WHERE b.id=%s FOR SHARE OF b,s,tr""",[supplier_id])
            supplier=cursor.fetchone()
            if not supplier or supplier[0]!="active" or supplier[1]!="approved" or supplier[2]!="published" or supplier[3]!="active":
                return JsonResponse({"detail":"Supplier must remain active, verified and published to be awarded."},status=409)
            today=date.today()
            items_snapshot=[]
            for line in lines:
                (qid,sid,qstatus,rfq_item_id,product_id,product_name,listing_id,sku,offer_id,
                 currency,unit_price,unit,quantity,validity,terms,notes,variant_id,warehouse_id,
                 quote_revision_number,quote_supersedes_quote_id,quote_revision_note)=line
                if validity < today:
                    return JsonResponse({"detail":"An expired quotation cannot be accepted."},status=409)
                cursor.execute(
                    """SELECT op.currency,op.unit,op.min_quantity,op.source_status,op.valid_from,op.valid_until,
                              l.status,l.publication_status
                       FROM impex_offer_price op JOIN impex_supplier_listing l ON l.id=op.supplier_listing_id
                       WHERE op.id=%s AND l.id=%s AND l.supplier_business_id=%s
                       FOR SHARE OF op,l""",
                    [offer_id,listing_id,supplier_id])
                offer=cursor.fetchone()
                if (not offer or offer[3] not in {"declared","verified"}
                    or offer[6] not in {"active","published"} or offer[7]!="published"
                    or offer[0].strip()!=currency.strip() or offer[1]!=unit or quantity<offer[2]
                    or (offer[4] and offer[4]>today) or (offer[5] and offer[5]<today)
                    or (offer[5] and validity>offer[5])):
                    return JsonResponse({"detail":"A quoted supplier offer is no longer eligible for award."},status=409)
                items_snapshot.append({
                    "rfq_item_id":rfq_item_id,"product_id":product_id,"product_name":product_name,
                    "supplier_listing_id":listing_id,"sku":sku,"offer_price_id":offer_id,
                    "saleor_variant_id":variant_id,"saleor_warehouse_id":warehouse_id,
                    "currency":currency.strip(),"unit_price":str(unit_price),"unit":unit,
                    "quantity":str(quantity),"validity_date":validity.isoformat(),
                    "delivery_terms":terms,"notes":notes,
                })
            snapshot={
                "schema_version":1,"rfq_id":rfq_id,"buyer_business_id":business_id,
                "supplier_business_id":supplier_id,"destination_country":rfq[2].strip(),
                "requested_delivery_date":rfq[3].isoformat() if rfq[3] else None,
                "quote_id":quote_id,"quote_revision_number":lines[0][18],
                "quote_supersedes_quote_id":lines[0][19],"quote_revision_note":lines[0][20],
                "accepted_at":datetime.now(timezone.utc).isoformat(),"items":items_snapshot,
            }
            cursor.execute(
                """INSERT INTO impex_trade_order_group
                   (id,buyer_business_id,rfq_id,status,accepted_quote_snapshot)
                   VALUES (%s,%s,%s,'accepted',%s::jsonb)""",
                [group_id,business_id,rfq_id,json.dumps(snapshot,sort_keys=True)])
            order_id=str(uuid.uuid4())
            external_reference=f"IMX-{date.today():%Y%m%d}-{order_id[:8].upper()}"
            warehouse_ids={item["saleor_warehouse_id"] for item in items_snapshot}
            saleor_warehouse_id=next(iter(warehouse_ids)) if len(warehouse_ids)==1 else None
            cursor.execute(
                """INSERT INTO impex_trade_order
                   (id,trade_order_group_id,supplier_business_id,external_reference,
                    saleor_warehouse_id,status,accepted_at,created_at,updated_at)
                   VALUES (%s,%s,%s,%s,%s,'accepted',now(),now(),now())""",
                [order_id,group_id,supplier_id,external_reference,saleor_warehouse_id])
            for item in items_snapshot:
                line_snapshot=dict(item)
                cursor.execute(
                    """INSERT INTO impex_trade_order_item
                       (id,trade_order_id,rfq_item_id,product_id,supplier_listing_id,offer_price_id,
                        sku,product_name,currency,unit_price,unit,quantity,validity_date,
                        delivery_terms,notes,line_snapshot)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                    [str(uuid.uuid4()),order_id,item["rfq_item_id"],item["product_id"],
                     item["supplier_listing_id"],item["offer_price_id"],item["sku"],
                     item["product_name"],item["currency"],item["unit_price"],item["unit"],
                     item["quantity"],item["validity_date"],item["delivery_terms"],item["notes"],
                     json.dumps(line_snapshot,sort_keys=True)])
            cursor.execute(
                """INSERT INTO impex_trade_order_event
                   (id,trade_order_id,actor_business_id,actor_user_id,event_type,to_status,source,metadata)
                   VALUES (%s,%s,%s,%s,'order_created','accepted','impex',%s::jsonb)""",
                [str(uuid.uuid4()),order_id,business_id,context["actor"]["id"],
                 json.dumps({"rfq_id":rfq_id,"quote_id":quote_id,"supplier_business_id":supplier_id})])
            cursor.execute(
                "UPDATE impex_supplier_quote SET status='accepted',updated_at=now() WHERE id=%s AND status='submitted'",
                [quote_id])
            cursor.execute(
                """UPDATE impex_supplier_quote SET status='not_selected',updated_at=now()
                   WHERE rfq_id=%s AND id<>%s AND status='submitted'""",[rfq_id,quote_id])
            cursor.execute("UPDATE impex_rfq SET status='awarded',updated_at=now() WHERE id=%s AND status='open'",[rfq_id])
            _audit(request,context["actor"]["id"],business_id,"procurement.quote_accepted",
                   "trade_order_group",group_id,{"rfq_id":rfq_id,"quote_id":quote_id,"supplier_business_id":supplier_id})
    return JsonResponse({"trade_order_group_id":group_id,"trade_order_id":order_id,
                         "external_reference":external_reference,"rfq_id":rfq_id,"quote_id":quote_id,
                         "supplier_business_id":supplier_id,"status":"accepted"},status=201)


@require_http_methods(["GET", "POST"])
def rfq_quotes(request, business_id, rfq_id):
    if request.method == "GET":
        context, error = authorize_request(request, business_id, "procurement.read")
        if error:
            return error
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM impex_rfq WHERE id=%s AND buyer_business_id=%s", [rfq_id,business_id])
            buyer_owns = cursor.fetchone() is not None
            if buyer_owns:
                query = """SELECT q.id,q.supplier_business_id,b.name,q.status,q.created_at,
                                  q.revision_number,q.supersedes_quote_id,q.revision_note,
                                  qi.currency,qi.unit_price,qi.unit,qi.quantity,qi.validity_date,qi.delivery_terms,
                                  qi.rfq_item_id,qi.notes
                           FROM impex_supplier_quote q JOIN impex_buyer_business b ON b.id=q.supplier_business_id
                           JOIN impex_supplier_quote_item qi ON qi.quote_id=q.id
                           WHERE q.rfq_id=%s ORDER BY q.created_at,q.id,qi.id"""
                params = [rfq_id]
            else:
                cursor.execute(
                    """SELECT 1 FROM impex_rfq_invitation
                       WHERE rfq_id=%s AND supplier_business_id=%s
                         AND response_status IN ('invited','responded')""", [rfq_id,business_id])
                if not cursor.fetchone():
                    return JsonResponse({"detail":"RFQ not found."},status=404)
                query = """SELECT q.id,q.supplier_business_id,b.name,q.status,q.created_at,
                                  q.revision_number,q.supersedes_quote_id,q.revision_note,
                                  qi.currency,qi.unit_price,qi.unit,qi.quantity,qi.validity_date,qi.delivery_terms,
                                  qi.rfq_item_id,qi.notes
                           FROM impex_supplier_quote q JOIN impex_buyer_business b ON b.id=q.supplier_business_id
                           JOIN impex_supplier_quote_item qi ON qi.quote_id=q.id
                           WHERE q.rfq_id=%s AND q.supplier_business_id=%s ORDER BY q.created_at,q.id,qi.id"""
                params = [rfq_id,business_id]
            cursor.execute(query, params)
            rows=cursor.fetchall()
        quotes={}
        for r in rows:
            q=quotes.setdefault(r[0],{"id":r[0],"supplier_business_id":r[1],"supplier_name":r[2],
                "status":r[3],"created_at":r[4].isoformat(),"revision_number":r[5],
                "supersedes_quote_id":r[6],"revision_note":r[7],"items":[]})
            q["items"].append({"rfq_item_id":r[14],"currency":r[8].strip(),"unit_price":str(r[9]),
                "unit":r[10],"quantity":str(r[11]),"validity_date":r[12].isoformat(),
                "delivery_terms":r[13],"notes":r[15]})
        return JsonResponse({"quotes":list(quotes.values())})

    context, error = authorize_request(request, business_id, "procurement.write")
    if error:
        return error
    data, error = _json_body(request, 32768)
    if error:
        return error
    supersedes_quote_id=data.get("supersedes_quote_id")
    revision_note=data.get("revision_note")
    if supersedes_quote_id is not None and (not isinstance(supersedes_quote_id,str) or not supersedes_quote_id.strip()):
        return JsonResponse({"detail":"supersedes_quote_id is invalid."},status=400)
    if revision_note is not None and (not isinstance(revision_note,str) or len(revision_note)>1000):
        return JsonResponse({"detail":"revision_note must be at most 1000 characters."},status=400)
    revision_note=revision_note.strip() if isinstance(revision_note,str) and revision_note.strip() else None
    lines = data.get("items")
    if not isinstance(lines,list) or not 1 <= len(lines) <= 50:
        return JsonResponse({"detail":"A quote must contain 1 to 50 priced items."},status=400)
    normalized=[]
    seen=set()
    for line in lines:
        if not isinstance(line,dict):
            return JsonResponse({"detail":"Each quote item must be an object."},status=400)
        required=("rfq_item_id","supplier_listing_id","offer_price_id","currency","unit","validity_date","delivery_terms")
        if any(not isinstance(line.get(k),str) or not line[k].strip() for k in required):
            return JsonResponse({"detail":"Each quote item requires RFQ item, listing, offer, currency, unit, validity date and delivery terms."},status=400)
        if line["rfq_item_id"] in seen:
            return JsonResponse({"detail":"An RFQ item may appear only once in a quote."},status=400)
        seen.add(line["rfq_item_id"])
        currency=line["currency"].strip().upper()
        if len(currency)!=3 or not currency.isalpha() or len(line["unit"])>32 or len(line["delivery_terms"])>120:
            return JsonResponse({"detail":"Currency, unit or delivery_terms is invalid."},status=400)
        try:
            price=_amount(line.get("unit_price"),"unit_price")
            quantity=_amount(line.get("quantity"),"quantity",positive=True)
            validity=_iso_date(line["validity_date"],"validity_date")
        except ValueError as exc:
            return JsonResponse({"detail":str(exc)},status=400)
        if validity < date.today():
            return JsonResponse({"detail":"Quote validity_date cannot be in the past."},status=400)
        notes=line.get("notes")
        if notes is not None and (not isinstance(notes,str) or len(notes)>2000):
            return JsonResponse({"detail":"Quote notes must be at most 2000 characters."},status=400)
        normalized.append((line["rfq_item_id"],line["supplier_listing_id"],line["offer_price_id"],
                           currency,price,line["unit"].strip(),quantity,validity,line["delivery_terms"].strip(),notes))
    quote_id=str(uuid.uuid4())
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT r.status,i.response_status FROM impex_rfq r JOIN impex_rfq_invitation i ON i.rfq_id=r.id
                       WHERE r.id=%s AND i.supplier_business_id=%s AND i.response_status IN ('invited','responded')
                       FOR UPDATE OF r,i""",[rfq_id,business_id])
                invitation=cursor.fetchone()
                if not invitation:
                    return JsonResponse({"detail":"An active invitation is required to quote this RFQ."},status=404)
                if invitation[0]!="open":
                    return JsonResponse({"detail":"RFQ is not open for quotations."},status=409)
                revision_number=1
                if supersedes_quote_id:
                    if invitation[1]!="responded":
                        return JsonResponse({"detail":"Only an existing submitted quote can be revised."},status=409)
                    cursor.execute(
                        """SELECT revision_number FROM impex_supplier_quote
                           WHERE id=%s AND rfq_id=%s AND supplier_business_id=%s AND status='submitted'
                           FOR UPDATE""",[supersedes_quote_id,rfq_id,business_id])
                    previous=cursor.fetchone()
                    if not previous:
                        return JsonResponse({"detail":"The quote to revise is not the active submitted revision."},status=409)
                    revision_number=previous[0]+1
                elif invitation[1]!="invited":
                    return JsonResponse({"detail":"A submitted quote already exists; use the revision endpoint."},status=409)
                cursor.execute("SELECT verification_status FROM impex_buyer_business WHERE id=%s AND status='active'",[business_id])
                supplier=cursor.fetchone()
                if not supplier or supplier[0]!="approved":
                    return JsonResponse({"detail":"Supplier company verification must be approved."},status=409)
                cursor.execute("SELECT id,product_id,quantity,unit FROM impex_rfq_item WHERE rfq_id=%s",[rfq_id])
                rfq_items={r[0]:r[1:] for r in cursor.fetchall()}
                if set(r[0] for r in normalized) != set(rfq_items):
                    return JsonResponse({"detail":"A quote must price every RFQ item exactly once."},status=400)
                for item_id,listing_id,offer_id,currency,price,unit,quantity,validity,terms,notes in normalized:
                    target=rfq_items.get(item_id)
                    if not target:
                        return JsonResponse({"detail":"Quote item does not belong to this RFQ."},status=400)
                    product_id,requested_qty,requested_unit=target
                    cursor.execute(
                        """SELECT l.product_id,l.status,l.publication_status,l.supplier_business_id,
                                  p.currency,p.unit,p.min_quantity,p.valid_from,p.valid_until,p.source_status,
                                  b.verification_status,s.publication_status
                           FROM impex_supplier_listing l
                           JOIN impex_offer_price p ON p.supplier_listing_id=l.id
                           JOIN impex_buyer_business b ON b.id=l.supplier_business_id AND b.status='active' AND b.deleted_at IS NULL
                           JOIN impex_supplier_profile s ON s.business_id=b.id
                           JOIN impex_business_trade_role tr ON tr.business_id=b.id AND tr.role='supplier' AND tr.status='active'
                           WHERE l.id=%s AND p.id=%s AND l.supplier_business_id=%s""",
                        [listing_id,offer_id,business_id])
                    offer=cursor.fetchone()
                    if not offer or offer[0]!=product_id or offer[1] not in {"published","active"} or offer[2] not in {"published"} or offer[9] not in {"declared","verified"} or offer[10]!="approved" or offer[11]!="published":
                        return JsonResponse({"detail":"Each quoted listing and offer must belong to this verified, published supplier and match the RFQ product."},status=409)
                    if offer[4].strip()!=currency or offer[5]!=unit or quantity!=requested_qty or unit!=requested_unit or quantity<offer[6]:
                        return JsonResponse({"detail":"Quote currency, unit and quantity must match the RFQ and satisfy offer MOQ."},status=400)
                    today=date.today()
                    if (offer[7] and offer[7]>today) or (offer[8] and offer[8]<today):
                        return JsonResponse({"detail":"The selected supplier offer is outside its validity period."},status=409)
                    if offer[8] and validity>offer[8]:
                        return JsonResponse({"detail":"Quote validity cannot extend beyond the selected offer's validity."},status=400)
                if supersedes_quote_id:
                    cursor.execute(
                        "UPDATE impex_supplier_quote SET status='superseded',updated_at=now() WHERE id=%s AND status='submitted'",
                        [supersedes_quote_id])
                cursor.execute(
                    """INSERT INTO impex_supplier_quote
                       (id,rfq_id,supplier_business_id,status,revision_number,supersedes_quote_id,revision_note)
                       VALUES (%s,%s,%s,'submitted',%s,%s,%s)""",
                    [quote_id,rfq_id,business_id,revision_number,supersedes_quote_id,revision_note])
                for values in normalized:
                    cursor.execute(
                        """INSERT INTO impex_supplier_quote_item
                           (id,quote_id,rfq_item_id,supplier_listing_id,offer_price_id,currency,unit_price,
                            unit,quantity,validity_date,delivery_terms,notes)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        [str(uuid.uuid4()),quote_id,*values])
                cursor.execute(
                    """UPDATE impex_rfq_invitation SET response_status='responded',responded_at=now()
                       WHERE rfq_id=%s AND supplier_business_id=%s""",[rfq_id,business_id])
                _audit(request,context["actor"]["id"],business_id,"procurement.quote_submitted",
                       "supplier_quote",quote_id,{"rfq_id":rfq_id,"item_count":len(normalized)})
    except IntegrityError:
        return JsonResponse({"detail":"A submitted quote already exists for this supplier and RFQ."},status=409)
    return JsonResponse({"quote":{"id":quote_id,"rfq_id":rfq_id,"status":"submitted",
                         "revision_number":revision_number,"supersedes_quote_id":supersedes_quote_id}},status=201)



@require_http_methods(["POST"])
def revise_supplier_quote(request,business_id,rfq_id,quote_id):
    data,error=_json_body(request,32768)
    if error:
        return error
    if not isinstance(data,dict):
        return JsonResponse({"detail":"Quote revision body must be an object."},status=400)
    if "supersedes_quote_id" in data:
        return JsonResponse({"detail":"supersedes_quote_id is assigned by the server."},status=400)
    data["supersedes_quote_id"]=quote_id
    request._body=json.dumps(data).encode("utf-8")
    return rfq_quotes(request,business_id,rfq_id)
