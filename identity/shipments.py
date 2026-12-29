from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import uuid
from datetime import date, datetime, timezone

from django.conf import settings
from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .authorization import authorize_request
from .catalog import _json_body, _page, _json_value
from .security import enforce_rate_limit, RateLimitExceeded, hash_secret, audit_event
from .vizion import (
    create_container_reference, VizionUnavailable, VizionRateLimited,
    VizionAuthenticationError, VizionQueryError,
)


SHIPMENT_STATUSES={"pending","booked","in_transit","arrived","available","delivered","exception","cancelled","unknown"}
EVENT_TYPES={
    "booking_confirmed","gate_in_origin","loaded_on_vessel","vessel_departed",
    "transshipment","vessel_arrived","discharged","gate_out_destination",
    "delivered","customs_hold","exception","other"
}
EVENT_STATUS={
    "booking_confirmed":"booked","gate_in_origin":"booked",
    "loaded_on_vessel":"in_transit","vessel_departed":"in_transit",
    "transshipment":"in_transit","vessel_arrived":"arrived",
    "discharged":"available","gate_out_destination":"available",
    "delivered":"delivered","customs_hold":"exception","exception":"exception",
}
SHIPMENT_SELECT="""SELECT s.id,s.trade_order_id,s.tracking_reference,s.carrier_scac,
 s.bill_of_lading,s.booking_number,s.origin_unlocode,s.destination_unlocode,
 s.origin_country,s.destination_country,s.vessel_name,s.vessel_imo,s.current_status,
 s.tracking_status,s.current_eta,s.departed_at,s.arrived_at,s.delivered_at,
 s.last_event_at,s.is_active,s.created_at,s.updated_at,g.buyer_business_id,
 buyer.name,o.supplier_business_id,supplier.name,o.external_reference
 FROM impex_shipment s
 JOIN impex_trade_order o ON o.id=s.trade_order_id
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


def _shipment_row(row):
    return {
        "id":row[0],"trade_order_id":row[1],"tracking_reference":row[2],
        "carrier_scac":row[3],"bill_of_lading":row[4],"booking_number":row[5],
        "origin_unlocode":row[6].strip() if row[6] else None,
        "destination_unlocode":row[7].strip() if row[7] else None,
        "origin_country":row[8].strip() if row[8] else None,
        "destination_country":row[9].strip() if row[9] else None,
        "vessel_name":row[10],"vessel_imo":row[11],"status":row[12],
        "tracking_status":row[13],"eta":row[14].isoformat() if row[14] else None,
        "departed_at":row[15].isoformat() if row[15] else None,
        "arrived_at":row[16].isoformat() if row[16] else None,
        "delivered_at":row[17].isoformat() if row[17] else None,
        "last_event_at":row[18].isoformat() if row[18] else None,
        "is_active":row[19],"created_at":row[20].isoformat(),
        "updated_at":row[21].isoformat(),"buyer_business_id":row[22],
        "buyer_name":row[23],"supplier_business_id":row[24],
        "supplier_name":row[25],"order_reference":row[26],
    }


def _parse_datetime(value,field,default_now=False):
    if value is None and default_now:
        return datetime.now(timezone.utc)
    if not isinstance(value,str):
        raise ValueError(f"{field} must be an ISO-8601 timestamp.")
    try:
        parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _event_type(description):
    text=(description or "").strip().lower()
    if not text:
        return "other"
    if "book" in text or "booking confirmed" in text:
        return "booking_confirmed"
    if "gate in" in text or "received at origin" in text:
        return "gate_in_origin"
    if "loaded on vessel" in text or "loaded aboard" in text:
        return "loaded_on_vessel"
    if "depart" in text or "sail" in text:
        return "vessel_departed"
    if "transship" in text:
        return "transshipment"
    if "arriv" in text:
        return "vessel_arrived"
    if "discharg" in text or "unloaded" in text:
        return "discharged"
    if "gate out" in text or "released from terminal" in text:
        return "gate_out_destination"
    if "deliver" in text:
        return "delivered"
    if "customs hold" in text:
        return "customs_hold"
    if "exception" in text or "delay" in text or "rollover" in text:
        return "exception"
    return "other"


def _status_for_event(event_type):
    return EVENT_STATUS.get(event_type)


def _update_current_from_events(shipment_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT occurred_at FROM impex_shipment_event
               WHERE shipment_id=%s AND planned=true AND event_type='vessel_arrived'
               ORDER BY occurred_at DESC,id DESC LIMIT 1""",[shipment_id])
        planned_eta=cursor.fetchone()
        eta=planned_eta[0] if planned_eta else None
        cursor.execute(
            """SELECT status_after,occurred_at,event_type FROM impex_shipment_event
               WHERE shipment_id=%s AND planned=false AND status_after IS NOT NULL
               ORDER BY occurred_at DESC,id DESC LIMIT 1""",[shipment_id])
        latest=cursor.fetchone()
        if not latest:
            cursor.execute("UPDATE impex_shipment SET current_eta=%s WHERE id=%s",[eta,shipment_id])
            return
        status,occurred_at,event_type=latest
        if status in {"arrived","delivered","cancelled"}:
            eta=None
        cursor.execute(
            """UPDATE impex_shipment SET current_status=%s,last_event_at=%s,current_eta=%s,
                 departed_at=CASE WHEN %s='vessel_departed' AND (departed_at IS NULL OR departed_at<%s)
                                   THEN %s ELSE departed_at END,
                 arrived_at=CASE WHEN %s='vessel_arrived' AND (arrived_at IS NULL OR arrived_at<%s)
                                  THEN %s ELSE arrived_at END,
                 delivered_at=CASE WHEN %s='delivered' AND (delivered_at IS NULL OR delivered_at<%s)
                                    THEN %s ELSE delivered_at END,
                 is_active=CASE WHEN %s IN ('delivered','cancelled') THEN false ELSE true END,
                 updated_at=now()
               WHERE id=%s""",
            [status,occurred_at,eta,event_type,occurred_at,occurred_at,event_type,occurred_at,occurred_at,
             event_type,occurred_at,occurred_at,status,shipment_id])


def _find_shipment_access(context,business_id,shipment_id,write=False):
    with connection.cursor() as cursor:
        cursor.execute(SHIPMENT_SELECT+" WHERE s.id=%s",[shipment_id])
        row=cursor.fetchone()
    if not row:
        return None,None
    if not _side_permission(context,business_id,row[22],row[24],write):
        return row,None
    return row,True


@require_http_methods(["GET"])
def shipment_collection(request,business_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    page,size=_page(request)
    if page is None:
        return JsonResponse({"detail":"page and page_size must be integers."},status=400)
    clauses=[]
    params=[]
    if "procurement.read" in context["permissions"]:
        clauses.append("g.buyer_business_id=%s");params.append(business_id)
    if "supplier.manage" in context["permissions"]:
        clauses.append("o.supplier_business_id=%s");params.append(business_id)
    if not clauses:
        return JsonResponse({"detail":"You do not have permission to view shipments."},status=403)
    where=["("+ " OR ".join(clauses)+")"]
    if request.GET.get("include_history","false").lower() not in {"true","false"}:
        return JsonResponse({"detail":"include_history must be true or false."},status=400)
    if request.GET.get("include_history","false").lower()!="true":
        where.append("s.is_active=true")
    status=request.GET.get("status","").strip().lower()
    if status:
        if status not in SHIPMENT_STATUSES:
            return JsonResponse({"detail":"Unsupported shipment status."},status=400)
        where.append("s.current_status=%s");params.append(status)
    container=request.GET.get("container_id","").strip().upper()
    if container:
        if len(container)>32:
            return JsonResponse({"detail":"container_id is too long."},status=400)
        where.append("EXISTS (SELECT 1 FROM impex_shipment_container c WHERE c.shipment_id=s.id AND c.container_id ILIKE %s)")
        params.append(f"%{container}%")
    vessel=request.GET.get("vessel","").strip()
    if vessel:
        if len(vessel)>100:
            return JsonResponse({"detail":"vessel is too long."},status=400)
        where.append("""(COALESCE(s.vessel_name,'') ILIKE %s OR COALESCE(s.vessel_imo,'') ILIKE %s
                         OR EXISTS (SELECT 1 FROM impex_shipment_event e WHERE e.shipment_id=s.id
                                    AND COALESCE(e.vessel_name,'') ILIKE %s))""")
        params.extend([f"%{vessel}%"]*3)
    vessel_imo=request.GET.get("vessel_imo","").strip()
    if vessel_imo:
        if not re.fullmatch(r"[0-9]{7}",vessel_imo):
            return JsonResponse({"detail":"vessel_imo must contain seven digits."},status=400)
        where.append("(s.vessel_imo=%s OR EXISTS (SELECT 1 FROM impex_shipment_event e WHERE e.shipment_id=s.id AND e.vessel_imo=%s))")
        params.extend([vessel_imo,vessel_imo])
    date_from=request.GET.get("date_from")
    date_to=request.GET.get("date_to")
    try:
        if date_from:
            date.fromisoformat(date_from)
        if date_to:
            date.fromisoformat(date_to)
        if date_from and date_to and date_from>date_to:
            raise ValueError
        if date_from or date_to:
            date_conditions=["e.shipment_id=s.id"]
            if date_from:
                date_conditions.append("e.occurred_at >= %s")
                params.append(date_from+"T00:00:00+00:00")
            if date_to:
                date_conditions.append("e.occurred_at < (%s::date + interval '1 day')")
                params.append(date_to)
            where.append("EXISTS (SELECT 1 FROM impex_shipment_event e WHERE "+" AND ".join(date_conditions)+")")
    except ValueError:
        return JsonResponse({"detail":"date_from and date_to must be valid ISO dates with date_from not after date_to."},status=400)
    for key,column in (("origin_country","s.origin_country"),("destination_country","s.destination_country")):
        value=request.GET.get(key,"").strip().upper()
        if value:
            if not re.fullmatch(r"[A-Z]{2}",value):
                return JsonResponse({"detail":f"{key} must be a two-letter country code."},status=400)
            where.append(f"{column}=%s")
            params.append(value)
    clause=" AND ".join(where)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT count(*) FROM impex_shipment s
               JOIN impex_trade_order o ON o.id=s.trade_order_id
               JOIN impex_trade_order_group g ON g.id=o.trade_order_group_id WHERE """+clause,params)
        total=cursor.fetchone()[0]
        cursor.execute(
            SHIPMENT_SELECT+" WHERE "+clause+" ORDER BY COALESCE(s.last_event_at,s.created_at) DESC,s.id LIMIT %s OFFSET %s",
            [*params,size,(page-1)*size])
        rows=cursor.fetchall()
    return JsonResponse({"shipments":[_shipment_row(row) for row in rows],
                         "pagination":{"page":page,"page_size":size,"total":total},
                         "view":"history" if request.GET.get("include_history")=="true" else "active"})


@require_http_methods(["POST"])
def create_order_shipment(request,business_id,order_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    try:
        enforce_rate_limit("shipment_create",request,limit=10,window_seconds=900)
    except RateLimitExceeded as exc:
        response=JsonResponse({"detail":"Shipment creation rate limit exceeded."},status=429)
        response["Retry-After"]=str(exc.retry_after)
        return response
    data,error=_json_body(request,16384)
    if error:
        return error
    if set(data)-{"containers","carrier_scac","bill_of_lading","booking_number",
                  "origin_unlocode","destination_unlocode","origin_country","destination_country"}:
        return JsonResponse({"detail":"Unsupported shipment fields."},status=400)
    containers=data.get("containers")
    if not isinstance(containers,list) or not 1<=len(containers)<=20:
        return JsonResponse({"detail":"containers must contain between 1 and 20 container IDs."},status=400)
    normalized=[]
    for value in containers:
        if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z]{4}[0-9]{7}",value.strip()):
            return JsonResponse({"detail":"Each container ID must follow the ISO 6346 four-letter/seven-digit format."},status=400)
        container=value.strip().upper()
        if container in normalized:
            return JsonResponse({"detail":"Duplicate container IDs are not allowed."},status=400)
        normalized.append(container)
    carrier=data.get("carrier_scac")
    if not isinstance(carrier,str) or not re.fullmatch(r"[A-Za-z0-9]{2,4}",carrier.strip()):
        return JsonResponse({"detail":"carrier_scac must contain 2 to 4 letters or digits."},status=400)
    carrier=carrier.strip().upper()
    def optional_text(key,max_length):
        value=data.get(key)
        if value is None or value=="":
            return None
        if not isinstance(value,str) or len(value.strip())>max_length:
            raise ValueError(f"{key} must be a string of at most {max_length} characters.")
        return value.strip()
    try:
        bol=optional_text("bill_of_lading",80)
        booking=optional_text("booking_number",80)
        origin_port=optional_text("origin_unlocode",5)
        destination_port=optional_text("destination_unlocode",5)
        origin_country=optional_text("origin_country",2)
        destination_country=optional_text("destination_country",2)
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    for key,value in (("origin_unlocode",origin_port),("destination_unlocode",destination_port)):
        if value and not re.fullmatch(r"[A-Za-z]{2}[A-Za-z0-9]{3}",value):
            return JsonResponse({"detail":f"{key} must be a five-character UN/LOCODE."},status=400)
    for key,value in (("origin_country",origin_country),("destination_country",destination_country)):
        if value and not re.fullmatch(r"[A-Za-z]{2}",value):
            return JsonResponse({"detail":f"{key} must be a two-letter country code."},status=400)
    shipment_id=str(uuid.uuid4())
    tracking_reference=f"IMX-SHP-{shipment_id[:10].upper()}"
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT o.status,g.buyer_business_id,o.supplier_business_id
                   FROM impex_trade_order o JOIN impex_trade_order_group g ON g.id=o.trade_order_group_id
                   WHERE o.id=%s FOR UPDATE OF o""",[order_id])
            order=cursor.fetchone()
            if not order:
                return JsonResponse({"detail":"Order not found."},status=404)
            if not _side_permission(context,business_id,order[1],order[2],write=True):
                return JsonResponse({"detail":"You do not have permission to create shipments for this order."},status=403)
            if order[0] in {"fulfilled","cancelled","reconciliation_required"}:
                return JsonResponse({"detail":"A shipment cannot be added to an order in its current status."},status=409)
            cursor.execute(
                """INSERT INTO impex_shipment
                   (id,trade_order_id,tracking_reference,carrier_scac,bill_of_lading,booking_number,
                    origin_unlocode,destination_unlocode,origin_country,destination_country,
                    current_status,tracking_status,created_by_business_id,created_by_user_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending','manual',%s,%s)""",
                [shipment_id,order_id,tracking_reference,carrier,bol,booking,
                 origin_port.upper() if origin_port else None,destination_port.upper() if destination_port else None,
                 origin_country.upper() if origin_country else None,destination_country.upper() if destination_country else None,
                 business_id,context["actor"]["id"]])
            for container_id in normalized:
                cursor.execute(
                    """INSERT INTO impex_shipment_container (id,shipment_id,container_id)
                       VALUES (%s,%s,%s)""",[str(uuid.uuid4()),shipment_id,container_id])
    provider_errors=[]
    subscriptions=[]
    base_url=settings.IMPEX_PUBLIC_BASE_URL.rstrip("/")
    provider_enabled=bool(os.getenv("VIZION_API_KEY","").strip()) and base_url.startswith("https://")
    if provider_enabled:
        for container_id in normalized:
            token=secrets.token_urlsafe(32)
            subscription_id=str(uuid.uuid4())
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO impex_shipment_provider_subscription
                       (id,shipment_id,container_id,provider,callback_token_hash,status)
                       VALUES (%s,%s,%s,'vizion',%s,'pending')""",
                    [subscription_id,shipment_id,container_id,hash_secret(token)])
            callback_url=f"{base_url}/api/webhooks/vizion/{token}"
            try:
                result=create_container_reference(
                    container_id=container_id,carrier_code=carrier,callback_url=callback_url)
                with connection.cursor() as cursor:
                    cursor.execute(
                        """UPDATE impex_shipment_provider_subscription
                           SET external_reference_id=%s,organization_id=%s,status='subscribed',
                               provider_metadata=%s::jsonb,updated_at=now()
                           WHERE id=%s""",
                        [result["reference_id"],result["organization_id"],
                         json.dumps(result["metadata"]),subscription_id])
                subscriptions.append({"container_id":container_id,"status":"subscribed"})
            except (VizionUnavailable,VizionRateLimited,VizionAuthenticationError,VizionQueryError) as exc:
                code=type(exc).__name__
                with connection.cursor() as cursor:
                    cursor.execute(
                        """UPDATE impex_shipment_provider_subscription
                           SET status='failed',provider_metadata=%s::jsonb,updated_at=now()
                           WHERE id=%s""",[json.dumps({"error_code":code}),subscription_id])
                provider_errors.append({"container_id":container_id,"error_code":code})
                subscriptions.append({"container_id":container_id,"status":"failed"})
        overall="subscribed" if any(x["status"]=="subscribed" for x in subscriptions) else "failed"
        with connection.cursor() as cursor:
            cursor.execute("UPDATE impex_shipment SET tracking_status=%s,updated_at=now() WHERE id=%s",[overall,shipment_id])
    with connection.cursor() as cursor:
        cursor.execute(SHIPMENT_SELECT+" WHERE s.id=%s",[shipment_id])
        row=cursor.fetchone()
    audit_event(context["actor"]["id"],"shipment.created","shipment",shipment_id,request)
    return JsonResponse({
        "shipment":_shipment_row(row),"containers":normalized,
        "provider_subscriptions":subscriptions,"provider_errors":provider_errors,
        "tracking_mode":"vizion" if provider_enabled else "manual"
    },status=201)


@require_http_methods(["GET"])
def shipment_detail(request,business_id,shipment_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    row,allowed=_find_shipment_access(context,business_id,shipment_id)
    if not row:
        return JsonResponse({"detail":"Shipment not found."},status=404)
    if not allowed:
        return JsonResponse({"detail":"You do not have permission to view this shipment."},status=403)
    with connection.cursor() as cursor:
        cursor.execute("SELECT container_id,container_iso FROM impex_shipment_container WHERE shipment_id=%s ORDER BY container_id",[shipment_id])
        containers=cursor.fetchall()
        cursor.execute(
            """SELECT event_type,description,raw_description,status_after,occurred_at,planned,
                      location,vessel_name,vessel_imo,source,provider,received_at
               FROM impex_shipment_event WHERE shipment_id=%s ORDER BY occurred_at,id""",[shipment_id])
        events=cursor.fetchall()
        cursor.execute(
            """SELECT provider,external_reference_id,status,provider_metadata,last_received_at
               FROM impex_shipment_provider_subscription WHERE shipment_id=%s ORDER BY created_at""",[shipment_id])
        subscriptions=cursor.fetchall()
    return JsonResponse({
        "shipment":_shipment_row(row),
        "containers":[{"container_id":r[0],"container_iso":r[1]} for r in containers],
        "events":[{
            "event_type":r[0],"description":r[1],"raw_description":r[2],
            "status_after":r[3],"occurred_at":r[4].isoformat(),"planned":r[5],
            "location":_json_value(r[6]),"vessel_name":r[7],"vessel_imo":r[8],
            "source":r[9],"provider":r[10],"received_at":r[11].isoformat()
        } for r in events],
        "provider_subscriptions":[{
            "provider":r[0],"external_reference_id":r[1],"status":r[2],
            "metadata":_json_value(r[3]),"last_received_at":r[4].isoformat() if r[4] else None
        } for r in subscriptions]
    })


@require_http_methods(["POST"])
def create_manual_shipment_event(request,business_id,shipment_id):
    context,error=authorize_request(request,business_id)
    if error:
        return error
    row,allowed=_find_shipment_access(context,business_id,shipment_id,write=True)
    if not row:
        return JsonResponse({"detail":"Shipment not found."},status=404)
    if not allowed:
        return JsonResponse({"detail":"You do not have permission to update this shipment."},status=403)
    data,error=_json_body(request,8192)
    if error:
        return error
    if set(data)-{"event_type","description","status_after","occurred_at","planned","location","vessel_name","vessel_imo"}:
        return JsonResponse({"detail":"Unsupported shipment event fields."},status=400)
    event_type=data.get("event_type")
    description=data.get("description")
    status_after=data.get("status_after")
    planned=data.get("planned",False)
    if event_type not in EVENT_TYPES or not isinstance(description,str) or not description.strip() or len(description)>500:
        return JsonResponse({"detail":"event_type and a description of at most 500 characters are required."},status=400)
    if not isinstance(planned,bool):
        return JsonResponse({"detail":"planned must be a boolean."},status=400)
    if planned:
        status_after=None
    elif status_after not in SHIPMENT_STATUSES-{"pending"}:
        return JsonResponse({"detail":"Unsupported status_after."},status=400)
    expected_status=EVENT_STATUS.get(event_type)
    if expected_status and not planned and status_after!=expected_status:
        return JsonResponse({"detail":"status_after does not match the selected event_type."},status=400)
    try:
        occurred_at=_parse_datetime(data.get("occurred_at"),"occurred_at",default_now=True)
    except ValueError as exc:
        return JsonResponse({"detail":str(exc)},status=400)
    location=data.get("location")
    if location is not None and not isinstance(location,dict):
        return JsonResponse({"detail":"location must be an object or null."},status=400)
    vessel_name=data.get("vessel_name")
    vessel_imo=data.get("vessel_imo")
    if vessel_name is not None and (not isinstance(vessel_name,str) or len(vessel_name)>120):
        return JsonResponse({"detail":"vessel_name must be at most 120 characters."},status=400)
    if vessel_imo is not None and (not isinstance(vessel_imo,str) or not re.fullmatch(r"[0-9]{7}",vessel_imo)):
        return JsonResponse({"detail":"vessel_imo must contain seven digits."},status=400)
    event_id=str(uuid.uuid4())
    raw=json.dumps(data,sort_keys=True)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_shipment_event
                   (id,shipment_id,provider,event_type,description,raw_description,status_after,
                    occurred_at,planned,location,vessel_name,vessel_imo,source,raw_payload)
                   VALUES (%s,%s,'manual',%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,'user_entered',%s::jsonb)""",
                [event_id,shipment_id,event_type,description.strip(),description.strip(),
                 status_after,occurred_at,planned,json.dumps(location) if location is not None else None,
                 vessel_name,vessel_imo,raw])
            if vessel_name or vessel_imo:
                cursor.execute(
                    """UPDATE impex_shipment SET vessel_name=COALESCE(%s,vessel_name),
                         vessel_imo=COALESCE(%s,vessel_imo),updated_at=now() WHERE id=%s""",
                    [vessel_name,vessel_imo,shipment_id])
        _update_current_from_events(shipment_id)
        audit_event(context["actor"]["id"],"shipment.event_created","shipment",shipment_id,request)
    return JsonResponse({"event_id":event_id,"shipment_id":shipment_id,"status_after":status_after},status=201)


@csrf_exempt
@require_http_methods(["POST"])
def vizion_webhook(request,callback_token):
    data,error=_json_body(request,2_000_000)
    if error:
        return error
    if not isinstance(data,dict):
        return JsonResponse({"detail":"Invalid webhook payload."},status=400)
    with connection.cursor() as cursor:
        cursor.execute(
            """SELECT ps.id,ps.shipment_id,ps.external_reference_id,ps.organization_id
               FROM impex_shipment_provider_subscription ps
               WHERE ps.provider='vizion' AND ps.callback_token_hash=%s AND ps.status='subscribed'""",
            [hash_secret(callback_token)])
        subscription=cursor.fetchone()
    if not subscription:
        return JsonResponse({"detail":"Webhook authorization failed."},status=404)
    subscription_id,shipment_id,reference_id,organization_id=subscription
    incoming_ref=data.get("reference_id")
    incoming_org=data.get("organization_id")
    update_id=data.get("id")
    payload=data.get("payload")
    if incoming_ref!=reference_id or not isinstance(update_id,str) or not isinstance(payload,dict):
        return JsonResponse({"detail":"Webhook payload does not match its tracking reference."},status=400)
    if organization_id and incoming_org!=organization_id:
        return JsonResponse({"detail":"Webhook organization does not match the subscription."},status=403)
    milestones=payload.get("milestones",[])
    if not isinstance(milestones,list):
        return JsonResponse({"detail":"milestones must be an array."},status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO impex_shipment_provider_delivery
                   (id,provider,external_event_id,subscription_id,payload)
                   VALUES (%s,'vizion',%s,%s,%s::jsonb)
                   ON CONFLICT (provider,external_event_id) DO NOTHING
                   RETURNING id""",
                [str(uuid.uuid4()),update_id,subscription_id,json.dumps(data)])
            delivery=cursor.fetchone()
            if not delivery:
                return JsonResponse({"received":True,"duplicate":True})
            for milestone in milestones:
                if not isinstance(milestone,dict):
                    continue
                description=milestone.get("description")
                timestamp=milestone.get("timestamp")
                if not isinstance(description,str) or not description.strip() or not isinstance(timestamp,str):
                    continue
                try:
                    occurred_at=_parse_datetime(timestamp,"milestone.timestamp")
                except ValueError:
                    continue
                planned=milestone.get("planned") is True
                event_type=_event_type(description)
                status_after=None if planned else _status_for_event(event_type)
                canonical=json.dumps({"reference_id":reference_id,"milestone":milestone},
                                     sort_keys=True,separators=(",",":"),default=str)
                event_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest()
                location=milestone.get("location")
                if not isinstance(location,dict):
                    location=None
                vessel_imo=milestone.get("vessel_imo")
                if not isinstance(vessel_imo,str) or not re.fullmatch(r"[0-9]{7}",vessel_imo):
                    vessel_imo=None
                vessel_name=milestone.get("vessel")
                if not isinstance(vessel_name,str):
                    vessel_name=None
                cursor.execute(
                    """INSERT INTO impex_shipment_event
                       (id,shipment_id,provider,provider_event_id,event_type,description,
                        raw_description,status_after,occurred_at,planned,location,vessel_name,
                        vessel_imo,source,raw_payload)
                       VALUES (%s,%s,'vizion',%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s::jsonb)
                       ON CONFLICT (provider,provider_event_id) DO NOTHING""",
                    [str(uuid.uuid4()),shipment_id,event_hash,event_type,description.strip(),
                     milestone.get("raw_description"),status_after,occurred_at,planned,
                     json.dumps(location) if location is not None else None,vessel_name,vessel_imo,
                     str(milestone.get("source") or "vizion"),json.dumps(milestone,default=str)])
                if vessel_name or vessel_imo:
                    cursor.execute(
                        """UPDATE impex_shipment SET vessel_name=COALESCE(%s,vessel_name),
                             vessel_imo=COALESCE(%s,vessel_imo) WHERE id=%s""",
                        [vessel_name,vessel_imo,shipment_id])
            origin=payload.get("origin_port") or {}
            destination=payload.get("destination_port") or {}
            if isinstance(origin,dict) or isinstance(destination,dict):
                origin_code=origin.get("unlocode") if isinstance(origin,dict) else None
                destination_code=destination.get("unlocode") if isinstance(destination,dict) else None
                cursor.execute(
                    """UPDATE impex_shipment SET
                         origin_unlocode=COALESCE(%s,origin_unlocode),
                         destination_unlocode=COALESCE(%s,destination_unlocode),
                         updated_at=now() WHERE id=%s""",
                    [origin_code,destination_code,shipment_id])
            cursor.execute(
                """UPDATE impex_shipment_provider_subscription
                   SET last_received_at=now(),status='subscribed',updated_at=now() WHERE id=%s""",
                [subscription_id])
            cursor.execute(
                """UPDATE impex_shipment_provider_delivery
                   SET processed_at=now() WHERE id=%s""",[delivery[0]])
        _update_current_from_events(shipment_id)
    return JsonResponse({"received":True,"duplicate":False})
