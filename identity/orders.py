from __future__ import annotations

import json
import uuid

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page, _json_value
from .security import audit_event


ORDER_SELECT="""SELECT o.id,o.trade_order_group_id,o.external_reference,o.status,
 o.saleor_order_id,o.saleor_warehouse_id,o.accepted_at,o.created_at,o.updated_at,
 g.buyer_business_id,buyer.name,o.supplier_business_id,supplier.name,g.rfq_id
 FROM impex_trade_order o
 JOIN impex_trade_order_group g ON g.id=o.trade_order_group_id
 JOIN impex_buyer_business buyer ON buyer.id=g.buyer_business_id
 JOIN impex_buyer_business supplier ON supplier.id=o.supplier_business_id"""


def _side_permission(context,business_id,buyer_id,supplier_id,write=False):
    if business_id==buyer_id:
        needed="procurement.write" if write else "procurement.read"
    elif business_id==supplier_id:
        needed="supplier.manage"
    else:
        return False
    return needed in context["permissions"]


def _order_header(row):
    return {
        "id":row[0],"trade_order_group_id":row[1],"external_reference":row[2],
        "status":row[3],"saleor_order_id":row[4],"saleor_warehouse_id":row[5],
        "accepted_at":row[6].isoformat(),"created_at":row[7].isoformat(),
        "updated_at":row[8].isoformat(),"buyer_business_id":row[9],
        "buyer_name":row[10],"supplier_business_id":row[11],
        "supplier_name":row[12],"rfq_id":row[13],
    }


@require_http_methods(["GET"])
def order_collection(request,business_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    page,size=_page(request)
    if page is None:
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    clauses=[]
    params=[]
    if "procurement.read" in context["permissions"]:
        clauses.append("g.buyer_business_id=%s")
        params.append(business_id)
    if "supplier.manage" in context["permissions"]:
        clauses.append("o.supplier_business_id=%s")
        params.append(business_id)
    if not clauses:
        return JsonResponse({"detail":"You do not have permission to view orders for this business."},status=403)
    where=" OR ".join(clauses)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT count(*) FROM impex_trade_order o
               JOIN impex_trade_order_group g ON g.id=o.trade_order_group_id WHERE """+where,params)
        total=cursor.fetchone()[0]
        cursor.execute(
            ORDER_SELECT+" WHERE "+where+" ORDER BY o.created_at DESC,o.id LIMIT %s OFFSET %s",
            [*params,size,(page-1)*size])
        rows=cursor.fetchall()
    orders=[_order_header(row) for row in rows]
    return JsonResponse({"orders":orders,"pagination":{"page":page,"page_size":size,"total":total}})


@require_http_methods(["GET"])
def order_detail(request,business_id,order_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    with connection.cursor() as cursor:
        cursor.execute(ORDER_SELECT+" WHERE o.id=%s",[order_id])
        row=cursor.fetchone()
        if not row:
            return JsonResponse({"detail":"Order not found."},status=404)
        if not _side_permission(context,business_id,row[9],row[11]):
            return JsonResponse({"detail":"You do not have permission to view this order."},status=403)
        cursor.execute(
            """SELECT id,rfq_item_id,product_id,supplier_listing_id,offer_price_id,sku,
                      product_name,currency,unit_price,unit,quantity,validity_date,
                      delivery_terms,notes,line_snapshot
               FROM impex_trade_order_item WHERE trade_order_id=%s ORDER BY created_at,id""",[order_id])
        item_rows=cursor.fetchall()
        cursor.execute(
            """SELECT id,event_type,from_status,to_status,note,source,metadata,occurred_at
               FROM impex_trade_order_event WHERE trade_order_id=%s ORDER BY occurred_at,id""",[order_id])
        event_rows=cursor.fetchall()
    items=[{
        "id":r[0],"rfq_item_id":r[1],"product_id":r[2],"supplier_listing_id":r[3],
        "offer_price_id":r[4],"sku":r[5],"product_name":r[6],"currency":r[7].strip(),
        "unit_price":str(r[8]),"unit":r[9],"quantity":str(r[10]),
        "validity_date":r[11].isoformat(),"delivery_terms":r[12],"notes":r[13],
        "snapshot":_json_value(r[14])
    } for r in item_rows]
    events=[{
        "id":r[0],"type":r[1],"from_status":r[2],"to_status":r[3],"note":r[4],
        "source":r[5],"metadata":_json_value(r[6]),"occurred_at":r[7].isoformat()
    } for r in event_rows]
    return JsonResponse({"order":_order_header(row),"items":items,"events":events})


@require_http_methods(["POST"])
def update_order_status(request,business_id,order_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    data,error=_json_body(request,4096)
    if error:
        return error
    if set(data)-{"status","note"}:
        return JsonResponse({"detail":"Only status and note are accepted."},status=400)
    target=data.get("status")
    if not isinstance(target,str):
        return JsonResponse({"detail":"status is required."},status=400)
    target=target.strip().lower()
    if target not in {"acknowledged","processing","fulfilled","cancelled"}:
        return JsonResponse({"detail":"Unsupported order status."},status=400)
    note=data.get("note")
    if note is not None and (not isinstance(note,str) or len(note.strip())>500):
        return JsonResponse({"detail":"note must be a string of at most 500 characters."},status=400)
    note=note.strip() if isinstance(note,str) and note.strip() else None

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(ORDER_SELECT+" WHERE o.id=%s FOR UPDATE OF o",[order_id])
            row=cursor.fetchone()
            if not row:
                return JsonResponse({"detail":"Order not found."},status=404)
            if not _side_permission(context,business_id,row[9],row[11],write=True):
                return JsonResponse({"detail":"You do not have permission to update this order."},status=403)
            current=row[3]
            if business_id==row[9]:
                allowed={"accepted":{"cancelled"},"acknowledged":{"cancelled"}}
            else:
                allowed={
                    "accepted":{"acknowledged","cancelled"},
                    "acknowledged":{"processing","cancelled"},
                    "processing":{"fulfilled"},
                }
            if target not in allowed.get(current,set()):
                return JsonResponse({"detail":f"Order cannot transition from {current} to {target}."},status=409)
            if target=="cancelled" and not note:
                return JsonResponse({"detail":"A cancellation note is required."},status=400)
            cursor.execute(
                "UPDATE impex_trade_order SET status=%s,updated_at=now() WHERE id=%s RETURNING updated_at",
                [target,order_id])
            updated_at=cursor.fetchone()[0]
            cursor.execute(
                """INSERT INTO impex_trade_order_event
                   (id,trade_order_id,actor_business_id,actor_user_id,event_type,
                    from_status,to_status,note,source,metadata)
                   VALUES (%s,%s,%s,%s,'status_changed',%s,%s,%s,'impex','{}'::jsonb)""",
                [str(uuid.uuid4()),order_id,business_id,context["actor"]["id"],current,target,note])
            audit_event(context["actor"]["id"],"procurement.order_status_changed",
                        "trade_order",order_id,request)
    return JsonResponse({"order_id":order_id,"status":target,"updated_at":updated_at.isoformat()})
