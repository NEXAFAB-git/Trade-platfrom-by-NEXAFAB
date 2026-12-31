"""IMPEX-owned RFQ/quote orchestration; synthetic supplier context only."""
from __future__ import annotations

import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from psycopg import Connection

from poc.saleor.money import format_unit_price


def new_id() -> str:
    return str(uuid.uuid4())


def create_supplier_offer(
    conn: Connection, *, supplier_business_id: str, product_id: str,
    saleor_variant_id: str, saleor_warehouse_id: str, sku: str,
    currency: str, unit_price: Decimal, unit: str, min_quantity: int,
) -> str:
    """Create a supplier listing and its initial price statement; return price ID."""
    format_unit_price(unit_price, currency)
    listing_id, price_id = new_id(), new_id()
    conn.execute(
        """INSERT INTO impex_supplier_listing
        (id,supplier_business_id,product_id,saleor_variant_id,saleor_warehouse_id,sku,status)
        VALUES (%s,%s,%s,%s,%s,%s,'active')""",
        (listing_id,supplier_business_id,product_id,saleor_variant_id,saleor_warehouse_id,sku),
    )
    conn.execute(
        """INSERT INTO impex_offer_price
        (id,supplier_listing_id,currency,unit_price,unit,min_quantity)
        VALUES (%s,%s,%s,%s,%s,%s)""",
        (price_id,listing_id,currency,unit_price,unit,min_quantity),
    )
    return price_id


def create_rfq(
    conn: Connection, *, buyer_business_id: str, product_id: str,
    quantity: int, unit: str, target_supplier_ids: list[str],
    destination_country: str,
) -> str:
    if quantity <= 0 or not target_supplier_ids:
        raise ValueError("RFQ needs a positive quantity and at least one supplier")
    targets = sorted(set(target_supplier_ids))
    supplier_rows = conn.execute(
        "SELECT id FROM impex_buyer_business WHERE id = ANY(%s) AND status='active'",
        (targets,),
    ).fetchall()
    if len(supplier_rows) != len(targets):
        raise ValueError("Every RFQ target must be an active canonical Business")
    rfq_id, item_id = new_id(), new_id()
    conn.execute(
        """INSERT INTO impex_rfq
        (id,buyer_business_id,destination_country,status)
        VALUES (%s,%s,%s,'open')""",
        (rfq_id,buyer_business_id,destination_country),
    )
    conn.execute(
        """INSERT INTO impex_rfq_item
        (id,rfq_id,product_id,quantity,unit) VALUES (%s,%s,%s,%s,%s)""",
        (item_id,rfq_id,product_id,quantity,unit),
    )
    for supplier_id in targets:
        conn.execute(
            """INSERT INTO impex_rfq_invitation
            (rfq_id,supplier_business_id,response_status)
            VALUES (%s,%s,'invited')""",
            (rfq_id,supplier_id),
        )
    return rfq_id


def submit_quote(
    conn: Connection, *, supplier_business_id: str, rfq_id: str,
    offer_id: str, unit_price: Decimal, currency: str, unit: str,
    quantity: int, validity_date: str, delivery_terms: str,
) -> str:
    """Synthetic supplier context is explicit; identity resolution is deferred."""
    target = conn.execute(
        """SELECT r.status FROM impex_rfq_invitation i
        JOIN impex_rfq r ON r.id=i.rfq_id
        WHERE i.rfq_id=%s AND i.supplier_business_id=%s
          AND i.response_status IN ('invited','responded')""",
        (rfq_id,supplier_business_id),
    ).fetchone()
    if not target:
        raise PermissionError("Supplier is not invited to this RFQ")
    if target[0] != "open":
        raise ValueError("RFQ is not open for quotations")
    try:
        parsed_validity = date.fromisoformat(validity_date)
    except ValueError as exc:
        raise ValueError("Quote validity_date must be an ISO date") from exc
    if parsed_validity < date.today():
        raise ValueError("Quote validity date cannot be in the past")
    offer = conn.execute(
        """SELECT l.id,l.product_id,p.currency,p.unit,p.min_quantity
        FROM impex_offer_price p
        JOIN impex_supplier_listing l ON l.id=p.supplier_listing_id
        WHERE p.id=%s AND l.supplier_business_id=%s
          AND l.status='active' AND p.source_status IN ('declared','verified')""",
        (offer_id,supplier_business_id),
    ).fetchone()
    if not offer:
        raise PermissionError("Offer does not belong to this supplier or is inactive")
    rfq_item = conn.execute(
        "SELECT id,product_id,quantity,unit FROM impex_rfq_item WHERE rfq_id=%s ORDER BY id LIMIT 1",
        (rfq_id,),
    ).fetchone()
    if not rfq_item or offer[1] != rfq_item[1] or unit != rfq_item[3] or Decimal(quantity) != rfq_item[2]:
        raise ValueError("Quote must match the RFQ product, requested quantity and unit")
    if offer[2].strip() != currency or offer[3] != unit or Decimal(quantity) < offer[4]:
        raise ValueError("Quote currency/unit must match the offer and meet its MOQ")
    format_unit_price(unit_price,currency)
    quote_id = new_id()
    conn.execute(
        """INSERT INTO impex_supplier_quote
        (id,rfq_id,supplier_business_id,status)
        VALUES (%s,%s,%s,'submitted')""",
        (quote_id,rfq_id,supplier_business_id),
    )
    conn.execute(
        """INSERT INTO impex_supplier_quote_item
        (id,quote_id,rfq_item_id,supplier_listing_id,offer_price_id,currency,
         unit_price,unit,quantity,validity_date,delivery_terms)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (new_id(),quote_id,rfq_item[0],offer[0],offer_id,currency,unit_price,
         unit,quantity,validity_date,delivery_terms),
    )
    conn.execute(
        """UPDATE impex_rfq_invitation SET response_status='responded',responded_at=now()
        WHERE rfq_id=%s AND supplier_business_id=%s""",
        (rfq_id,supplier_business_id),
    )
    return quote_id


def list_supplier_quotes(
    conn: Connection, *, supplier_business_id: str, rfq_id: str
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT q.id,i.currency,i.unit_price,i.unit,i.quantity,
        i.validity_date::text,i.delivery_terms,q.status
        FROM impex_supplier_quote q
        JOIN impex_supplier_quote_item i ON i.quote_id=q.id
        WHERE q.rfq_id=%s AND q.supplier_business_id=%s ORDER BY q.id""",
        (rfq_id,supplier_business_id),
    ).fetchall()
    keys=("id","currency","unit_price","unit","quantity","validity_date","delivery_terms","status")
    return [
        dict(zip(keys,(row[0],row[1],format_unit_price(row[2],row[1].strip()),*row[3:])))
        for row in rows
    ]


def accept_quote(
    conn: Connection, *, buyer_business_id: str, quote_id: str,
    buyer_email: str, saleor_channel_id: str,
) -> dict[str, Any]:
    """Award one quote atomically and freeze its commercial terms."""
    owner = conn.execute(
        """SELECT q.rfq_id FROM impex_supplier_quote q
        JOIN impex_rfq r ON r.id=q.rfq_id
        WHERE q.id=%s AND r.buyer_business_id=%s""",
        (quote_id,buyer_business_id),
    ).fetchone()
    if not owner:
        raise LookupError("Quote not found for this buyer")
    rfq_id=owner[0]
    rfq=conn.execute("SELECT status FROM impex_rfq WHERE id=%s FOR UPDATE",(rfq_id,)).fetchone()
    if not rfq or rfq[0]!="open":
        raise ValueError("RFQ is not open for quote acceptance")
    quote=conn.execute(
        """SELECT q.id,q.rfq_id,q.supplier_business_id,q.status,
          qi.offer_price_id,qi.currency,qi.unit_price,qi.unit,qi.quantity,
          qi.validity_date,qi.delivery_terms,l.saleor_variant_id,l.saleor_warehouse_id,
          r.buyer_business_id,ri.product_id
        FROM impex_supplier_quote q
        JOIN impex_supplier_quote_item qi ON qi.quote_id=q.id
        JOIN impex_supplier_listing l ON l.id=qi.supplier_listing_id
        JOIN impex_rfq r ON r.id=q.rfq_id
        JOIN impex_rfq_item ri ON ri.id=qi.rfq_item_id
        WHERE q.id=%s AND r.buyer_business_id=%s AND q.status='submitted'
        FOR UPDATE OF q""",
        (quote_id,buyer_business_id),
    ).fetchone()
    if not quote:
        raise LookupError("Quote is no longer available for acceptance")
    (qid,rfq_id,supplier_id,_,offer_id,currency,unit_price,unit,quantity,
     validity,terms,variant_id,warehouse_id,_,product_id)=quote
    quantity_decimal = Decimal(quantity)
    if quantity_decimal != quantity_decimal.to_integral_value():
        raise ValueError("Saleor order line quantity must be a whole number in this POC")
    quantity = int(quantity_decimal)
    if validity < date.today():
        raise ValueError("Quote has expired and cannot be accepted")
    snapshot={
        "quote_id":qid,"rfq_id":rfq_id,"buyer_business_id":buyer_business_id,
        "supplier_business_id":supplier_id,"offer_id":offer_id,"product_id":product_id,
        "saleor_variant_id":variant_id,"saleor_warehouse_id":warehouse_id,
        "currency":currency.strip(),"unit_price":format_unit_price(unit_price,currency.strip()),
        "unit":unit,"quantity":quantity,"validity_date":str(validity),"delivery_terms":terms,
    }
    group_id=new_id()
    conn.execute(
        """INSERT INTO impex_trade_order_group
        (id,buyer_business_id,rfq_id,status,accepted_quote_snapshot)
        VALUES (%s,%s,%s,'pending_saleor',%s::jsonb)""",
        (group_id,buyer_business_id,rfq_id,json.dumps(snapshot,sort_keys=True)),
    )
    conn.execute("UPDATE impex_supplier_quote SET status='accepted' WHERE id=%s",(qid,))
    conn.execute(
        """UPDATE impex_supplier_quote SET status='not_selected'
        WHERE rfq_id=%s AND id<>%s AND status='submitted'""",(rfq_id,qid))
    conn.execute("UPDATE impex_rfq SET status='awarded' WHERE id=%s AND status='open'",(rfq_id,))
    return {
        "trade_order_group_id":group_id,"supplier_business_id":supplier_id,
        "saleor_warehouse_id":warehouse_id,"snapshot":snapshot,
        "saleor_input":{"channel_id":saleor_channel_id,"buyer_email":buyer_email,
            "lines":[{"variantId":variant_id,"quantity":quantity,
                      "price":format_unit_price(unit_price,currency.strip())}]},
    }


class SaleorOrderReconciliationRequired(RuntimeError):
    """A prior Saleor create attempt may have succeeded; never blindly retry it."""


def create_saleor_order_for_accepted_quote(
    conn: Connection, *, accepted: dict[str, Any], saleor_client: Any,
) -> str:
    """Persist an at-most-once operation barrier before calling Saleor."""
    group_id=accepted["trade_order_group_id"]
    supplier_id=accepted["supplier_business_id"]
    existing=conn.execute(
        """SELECT id,saleor_order_id,status FROM impex_trade_order
        WHERE trade_order_group_id=%s AND supplier_business_id=%s""",
        (group_id,supplier_id),
    ).fetchone()
    if existing:
        operation_id,order_id,status=existing
        if status=="accepted" and order_id:
            return order_id
        raise SaleorOrderReconciliationRequired(
            f"Saleor order operation {operation_id} is {status}; reconcile its external reference before retrying")
    operation_id=new_id()
    external_reference=f"impex:{group_id}:{supplier_id}"
    conn.execute(
        """INSERT INTO impex_trade_order
        (id,trade_order_group_id,supplier_business_id,saleor_order_id,
         external_reference,saleor_warehouse_id,status)
        VALUES (%s,%s,%s,NULL,%s,%s,'accepted')""",
        (operation_id,group_id,supplier_id,external_reference,accepted["saleor_warehouse_id"]),
    )
    conn.commit()
    payload=accepted["saleor_input"]
    try:
        order=saleor_client.create_draft_order(
            channel_id=payload["channel_id"],buyer_email=payload["buyer_email"],
            lines=payload["lines"],impex_group_id=group_id,
            impex_quote_id=accepted["snapshot"]["quote_id"],
            external_reference=external_reference)
        saleor_order_id=order["id"]
        conn.execute(
            """UPDATE impex_trade_order SET saleor_order_id=%s,updated_at=now()
            WHERE id=%s AND status='accepted'""",(saleor_order_id,operation_id))
        conn.execute("UPDATE impex_trade_order_group SET status='saleor_draft_created' WHERE id=%s",(group_id,))
        conn.commit()
        return saleor_order_id
    except Exception as exc:
        conn.execute(
            """UPDATE impex_trade_order SET status='reconciliation_required',updated_at=now()
            WHERE id=%s AND status='accepted' AND saleor_order_id IS NULL""",(operation_id,))
        conn.commit()
        raise SaleorOrderReconciliationRequired(
            f"Saleor create attempt {operation_id} has an ambiguous outcome; reconcile {external_reference} before retrying") from exc
