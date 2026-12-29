"""IMPEX-owned RFQ/quote orchestration; no real auth or invitations in this POC."""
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
    format_unit_price(unit_price, currency)
    offer_id = new_id()
    conn.execute(
        """INSERT INTO impex_supplier_offer
        (id, supplier_business_id, product_id, saleor_variant_id,
         saleor_warehouse_id, sku, currency, unit_price, unit, min_quantity, status)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'active')""",
        (offer_id, supplier_business_id, product_id, saleor_variant_id,
         saleor_warehouse_id, sku, currency, unit_price, unit, min_quantity),
    )
    return offer_id


def create_rfq(
    conn: Connection, *, buyer_business_id: str, product_id: str,
    quantity: int, unit: str, target_supplier_ids: list[str],
    destination_country: str,
) -> str:
    if quantity <= 0 or not target_supplier_ids:
        raise ValueError("RFQ needs a positive quantity and at least one supplier")
    supplier_rows = conn.execute(
        "SELECT id FROM impex_poc_supplier_business WHERE id = ANY(%s) AND status='active'",
        (sorted(set(target_supplier_ids)),),
    ).fetchall()
    if len(supplier_rows) != len(set(target_supplier_ids)):
        raise ValueError("Every RFQ target must be an active POC supplier business")
    rfq_id = new_id()
    conn.execute(
        """INSERT INTO impex_rfq
        (id,buyer_business_id,destination_country,status)
        VALUES (%s,%s,%s,'open')""",
        (rfq_id, buyer_business_id, destination_country),
    )
    conn.execute(
        "INSERT INTO impex_rfq_item (id,rfq_id,product_id,quantity,unit) VALUES (%s,%s,%s,%s,%s)",
        (new_id(), rfq_id, product_id, quantity, unit),
    )
    for supplier_id in sorted(set(target_supplier_ids)):
        conn.execute(
            "INSERT INTO impex_rfq_target (rfq_id,supplier_business_id) VALUES (%s,%s)",
            (rfq_id, supplier_id),
        )
    return rfq_id


def submit_quote(
    conn: Connection, *, supplier_business_id: str, rfq_id: str,
    offer_id: str, unit_price: Decimal, currency: str, unit: str,
    quantity: int, validity_date: str, delivery_terms: str,
) -> str:
    """Synthetic supplier context is explicit; real identity resolution is deferred."""
    target = conn.execute(
        """SELECT r.status FROM impex_rfq_target t
        JOIN impex_rfq r ON r.id=t.rfq_id
        WHERE t.rfq_id=%s AND t.supplier_business_id=%s""",
        (rfq_id, supplier_business_id),
    ).fetchone()
    if not target:
        raise PermissionError("Supplier is not a target of this RFQ")
    if target[0] != "open":
        raise ValueError("RFQ is not open for quotations")
    try:
        parsed_validity = date.fromisoformat(validity_date)
    except ValueError as exc:
        raise ValueError("Quote validity_date must be an ISO date") from exc
    if parsed_validity < date.today():
        raise ValueError("Quote validity date cannot be in the past")
    offer = conn.execute(
        """SELECT product_id, currency, unit, min_quantity
        FROM impex_supplier_offer WHERE id=%s AND supplier_business_id=%s AND status='active'""",
        (offer_id, supplier_business_id),
    ).fetchone()
    if not offer:
        raise PermissionError("Offer does not belong to this supplier or is inactive")
    rfq_item = conn.execute(
        "SELECT product_id, quantity, unit FROM impex_rfq_item WHERE rfq_id=%s LIMIT 1",
        (rfq_id,),
    ).fetchone()
    if not rfq_item or offer[0] != rfq_item[0] or unit != rfq_item[2] or quantity != rfq_item[1]:
        raise ValueError("Quote must match the RFQ product, requested quantity and unit")
    if offer[1] != currency or offer[2] != unit or quantity < offer[3]:
        raise ValueError("Quote currency/unit must match the offer and meet its MOQ")
    format_unit_price(unit_price, currency)
    quote_id = new_id()
    conn.execute(
        """INSERT INTO impex_supplier_quote
        (id,rfq_id,supplier_business_id,offer_id,currency,unit_price,unit,
         quantity,validity_date,delivery_terms,status)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'submitted')""",
        (quote_id,rfq_id,supplier_business_id,offer_id,currency,unit_price,
         unit,quantity,validity_date,delivery_terms),
    )
    return quote_id


def list_supplier_quotes(
    conn: Connection, *, supplier_business_id: str, rfq_id: str
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT id,currency,unit_price,unit,quantity,validity_date::text,
        delivery_terms,status FROM impex_supplier_quote
        WHERE rfq_id=%s AND supplier_business_id=%s ORDER BY id""",
        (rfq_id, supplier_business_id),
    ).fetchall()
    return [
        dict(zip(("id","currency","unit_price","unit","quantity","validity_date","delivery_terms","status"),
                 (row[0], row[1], format_unit_price(row[2], row[1].strip()), *row[3:])))
        for row in rows
    ]


def accept_quote(
    conn: Connection, *, buyer_business_id: str, quote_id: str,
    buyer_email: str, saleor_channel_id: str,
) -> dict[str, Any]:
    """Atomically award one RFQ quote and freeze its commercial terms.

    Locking the parent RFQ serializes competing awards across different quote
    rows. A partial unique index is the final database-level safety net.
    """
    owner = conn.execute(
        """SELECT q.rfq_id FROM impex_supplier_quote q
           JOIN impex_rfq r ON r.id=q.rfq_id
           WHERE q.id=%s AND r.buyer_business_id=%s""",
        (quote_id, buyer_business_id),
    ).fetchone()
    if not owner:
        raise LookupError("Quote not found for this buyer")

    rfq_id = owner[0]
    rfq = conn.execute(
        "SELECT status FROM impex_rfq WHERE id=%s FOR UPDATE",
        (rfq_id,),
    ).fetchone()
    if not rfq or rfq[0] != "open":
        raise ValueError("RFQ is not open for quote acceptance")

    quote = conn.execute(
        """SELECT q.id,q.rfq_id,q.supplier_business_id,q.offer_id,q.currency,
                  q.unit_price,q.unit,q.quantity,q.validity_date,q.delivery_terms,
                  o.saleor_variant_id,o.saleor_warehouse_id,r.buyer_business_id,
                  i.product_id
           FROM impex_supplier_quote q
           JOIN impex_supplier_offer o ON o.id=q.offer_id
           JOIN impex_rfq r ON r.id=q.rfq_id
           JOIN impex_rfq_item i ON i.rfq_id=r.id
           WHERE q.id=%s AND r.buyer_business_id=%s AND q.status='submitted'
           FOR UPDATE OF q""",
        (quote_id, buyer_business_id),
    ).fetchone()
    if not quote:
        raise LookupError("Quote is no longer available for acceptance")

    (qid,rfq_id,supplier_id,offer_id,currency,unit_price,unit,quantity,
     validity,terms,variant_id,warehouse_id,_,product_id)=quote
    if validity < date.today():
        raise ValueError("Quote has expired and cannot be accepted")

    snapshot = {
        "quote_id": qid, "rfq_id": rfq_id, "buyer_business_id": buyer_business_id,
        "supplier_business_id": supplier_id, "offer_id": offer_id,
        "product_id": product_id, "saleor_variant_id": variant_id,
        "saleor_warehouse_id": warehouse_id, "currency": currency,
        "unit_price": format_unit_price(unit_price, currency.strip()), "unit": unit, "quantity": quantity,
        "validity_date": str(validity), "delivery_terms": terms,
    }
    group_id = new_id()
    conn.execute(
        """INSERT INTO impex_trade_order_group
        (id,buyer_business_id,rfq_id,status,accepted_quote_snapshot)
        VALUES (%s,%s,%s,'pending_saleor',%s::jsonb)""",
        (group_id,buyer_business_id,rfq_id,json.dumps(snapshot,sort_keys=True)),
    )
    conn.execute(
        "UPDATE impex_supplier_quote SET status='accepted' WHERE id=%s", (qid,)
    )
    conn.execute(
        """UPDATE impex_supplier_quote SET status='not_selected'
        WHERE rfq_id=%s AND id<>%s AND status='submitted'""",
        (rfq_id,qid),
    )
    conn.execute(
        "UPDATE impex_rfq SET status='awarded' WHERE id=%s AND status='open'",
        (rfq_id,),
    )
    return {
        "trade_order_group_id": group_id,
        "supplier_business_id": supplier_id,
        "saleor_warehouse_id": warehouse_id,
        "snapshot": snapshot,
        "saleor_input": {
            "channel_id": saleor_channel_id,
            "buyer_email": buyer_email,
            "lines": [{
                "variantId": variant_id,
                "quantity": quantity,
                "price": format_unit_price(unit_price, currency.strip()),
            }],
        },
    }

class SaleorOrderReconciliationRequired(RuntimeError):
    """A prior Saleor create attempt may have succeeded; never blindly retry it."""


def create_saleor_order_for_accepted_quote(
    conn: Connection, *, accepted: dict[str, Any], saleor_client: Any,
) -> str:
    """Create one Saleor draft order with durable at-most-once attempt tracking.

    The operation row is committed before the network call. If the call or its
    response is ambiguous, the row is retained as reconciliation_required and
    automatic retries are blocked. An operator must reconcile the stable
    externalReference in Saleor before deciding whether to attach or retry.
    """
    group_id = accepted["trade_order_group_id"]
    supplier_id = accepted["supplier_business_id"]
    existing = conn.execute(
        """SELECT id,saleor_order_id,status FROM impex_trade_order
        WHERE trade_order_group_id=%s AND supplier_business_id=%s""",
        (group_id, supplier_id),
    ).fetchone()
    if existing:
        operation_id, order_id, status = existing
        if status == "draft" and order_id:
            return order_id
        raise SaleorOrderReconciliationRequired(
            f"Saleor order operation {operation_id} is {status}; reconcile its external reference before retrying"
        )

    operation_id = new_id()
    external_reference = f"impex:{group_id}:{supplier_id}"
    conn.execute(
        """INSERT INTO impex_trade_order
        (id,trade_order_group_id,supplier_business_id,saleor_order_id,
         external_reference,saleor_warehouse_id,status)
        VALUES (%s,%s,%s,NULL,%s,%s,'creating')""",
        (operation_id,group_id,supplier_id,external_reference,accepted["saleor_warehouse_id"]),
    )
    # Commit the idempotency barrier before calling a remote system. This is
    # intentional: a process crash must not erase evidence of an attempted create.
    conn.commit()

    payload = accepted["saleor_input"]
    try:
        order = saleor_client.create_draft_order(
            channel_id=payload["channel_id"], buyer_email=payload["buyer_email"],
            lines=payload["lines"], impex_group_id=group_id,
            impex_quote_id=accepted["snapshot"]["quote_id"],
            external_reference=external_reference,
        )
        saleor_order_id = order["id"]
        conn.execute(
            """UPDATE impex_trade_order
            SET saleor_order_id=%s,status='draft',updated_at=now()
            WHERE id=%s AND status='creating'""",
            (saleor_order_id,operation_id),
        )
        conn.execute(
            "UPDATE impex_trade_order_group SET status='saleor_draft_created' WHERE id=%s",
            (group_id,),
        )
        conn.commit()
        return saleor_order_id
    except Exception as exc:
        conn.execute(
            """UPDATE impex_trade_order
            SET status='reconciliation_required',updated_at=now()
            WHERE id=%s AND status='creating'""",
            (operation_id,),
        )
        conn.commit()
        raise SaleorOrderReconciliationRequired(
            f"Saleor create attempt {operation_id} has an ambiguous outcome; reconcile {external_reference} before retrying"
        ) from exc
