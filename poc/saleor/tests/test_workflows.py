"""PostgreSQL-backed commerce workflow tests; actors are synthetic test context."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import psycopg

from poc.saleor.workflows import (
    SaleorOrderReconciliationRequired,
    accept_quote,
    create_rfq,
    create_saleor_order_for_accepted_quote,
    create_supplier_offer,
    list_supplier_quotes,
    submit_quote,
)


def seed_two_quotes(db):
    ox = create_supplier_offer(db, supplier_business_id="supplier-x", product_id="cotton-towel",
        saleor_variant_id="variant-x", saleor_warehouse_id="warehouse-x", sku="TOWEL-X",
        currency="USD", unit_price=Decimal("2.10"), unit="piece", min_quantity=100)
    oy = create_supplier_offer(db, supplier_business_id="supplier-y", product_id="cotton-towel",
        saleor_variant_id="variant-y", saleor_warehouse_id="warehouse-y", sku="TOWEL-Y",
        currency="USD", unit_price=Decimal("2.05"), unit="piece", min_quantity=100)
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=500,
        unit="piece", target_supplier_ids=["supplier-x", "supplier-y"], destination_country="CH")
    qx = submit_quote(db, supplier_business_id="supplier-x", rfq_id=rfq, offer_id=ox,
        unit_price=Decimal("2.08"), currency="USD", unit="piece", quantity=500,
        validity_date=(date.today() + timedelta(days=30)).isoformat(), delivery_terms="FOB Karachi")
    qy = submit_quote(db, supplier_business_id="supplier-y", rfq_id=rfq, offer_id=oy,
        unit_price=Decimal("2.03"), currency="USD", unit="piece", quantity=500,
        validity_date=(date.today() + timedelta(days=30)).isoformat(), delivery_terms="CIF Basel")
    return rfq, qx, qy


def test_two_suppliers_quote_same_rfq_and_buyer_accepts_one(db):
    rfq, qx, qy = seed_two_quotes(db)
    assert [q["id"] for q in list_supplier_quotes(db, supplier_business_id="supplier-x", rfq_id=rfq)] == [qx]
    assert [q["id"] for q in list_supplier_quotes(db, supplier_business_id="supplier-y", rfq_id=rfq)] == [qy]
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=qy,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    assert accepted["snapshot"]["supplier_business_id"] == "supplier-y"
    assert accepted["snapshot"]["unit_price"] == "2.03"
    assert accepted["saleor_input"]["lines"][0] == {"variantId": "variant-y", "quantity": 500, "price": "2.03"}
    assert accepted["saleor_warehouse_id"] == "warehouse-y"
    assert dict(db.execute("SELECT id,status FROM impex_supplier_quote").fetchall()) == {qx: "not_selected", qy: "accepted"}


def test_supplier_cannot_submit_quote_for_another_suppliers_listing(db):
    offer = create_supplier_offer(db, supplier_business_id="supplier-y", product_id="cotton-towel",
        saleor_variant_id="variant-y", saleor_warehouse_id="warehouse-y", sku="TOWEL-Y",
        currency="USD", unit_price=Decimal("2.05"), unit="piece", min_quantity=10)
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=50,
        unit="piece", target_supplier_ids=["supplier-x", "supplier-y"], destination_country="CH")
    with pytest.raises(PermissionError):
        submit_quote(db, supplier_business_id="supplier-x", rfq_id=rfq, offer_id=offer,
            unit_price=Decimal("2.00"), currency="USD", unit="piece", quantity=50,
            validity_date=(date.today() + timedelta(days=30)).isoformat(), delivery_terms="EXW")


def test_quote_acceptance_is_scoped_to_buyer_business(db):
    _, _, quote = seed_two_quotes(db)
    with pytest.raises(LookupError):
        accept_quote(db, buyer_business_id="buyer-b", quote_id=quote,
            buyer_email="other@example.test", saleor_channel_id="channel-id")


def test_accepted_quote_snapshot_is_immutable(db):
    offer = create_supplier_offer(db, supplier_business_id="supplier-x", product_id="cotton-towel",
        saleor_variant_id="variant-x", saleor_warehouse_id="warehouse-x", sku="TOWEL-X",
        currency="USD", unit_price=Decimal("2.10"), unit="piece", min_quantity=10)
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=20,
        unit="piece", target_supplier_ids=["supplier-x"], destination_country="CH")
    quote = submit_quote(db, supplier_business_id="supplier-x", rfq_id=rfq, offer_id=offer,
        unit_price=Decimal("2.10"), currency="USD", unit="piece", quantity=20,
        validity_date=(date.today() + timedelta(days=30)).isoformat(), delivery_terms="FOB")
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        with db.transaction():
            db.execute("UPDATE impex_supplier_quote_item SET unit_price=99 WHERE quote_id=%s", (quote,))
    snapshot = db.execute("SELECT accepted_quote_snapshot FROM impex_trade_order_group WHERE id=%s",
        (accepted["trade_order_group_id"],)).fetchone()[0]
    assert snapshot["unit_price"] == "2.10"
    with pytest.raises(psycopg.errors.RaiseException):
        db.execute("UPDATE impex_trade_order_group SET accepted_quote_snapshot='{}' WHERE id=%s",
            (accepted["trade_order_group_id"],))


def test_saleor_order_mapping_retains_supplier_and_warehouse(db):
    _, _, quote = seed_two_quotes(db)
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")

    class FakeSaleor:
        def create_draft_order(self, **kwargs):
            assert kwargs["lines"][0]["price"] == "2.03"
            return {"id": "saleor-order-y", "number": "1002"}

    order_id = create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=FakeSaleor())
    assert db.execute("SELECT supplier_business_id,saleor_warehouse_id,status FROM impex_trade_order WHERE saleor_order_id=%s",
        (order_id,)).fetchone() == ("supplier-y", "warehouse-y", "accepted")
    assert db.execute("SELECT status FROM impex_trade_order_group WHERE id=%s",
        (accepted["trade_order_group_id"],)).fetchone()[0] == "saleor_draft_created"


def test_supplier_unit_price_can_use_precision_beyond_currency_minor_units(db):
    offer = create_supplier_offer(db, supplier_business_id="supplier-x", product_id="cotton-towel",
        saleor_variant_id="variant-x", saleor_warehouse_id="warehouse-x", sku="TOWEL-PRECISE",
        currency="USD", unit_price=Decimal("2.031"), unit="piece", min_quantity=10)
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=20,
        unit="piece", target_supplier_ids=["supplier-x"], destination_country="CH")
    quote = submit_quote(db, supplier_business_id="supplier-x", rfq_id=rfq, offer_id=offer,
        unit_price=Decimal("2.031"), currency="USD", unit="piece", quantity=20,
        validity_date=(date.today() + timedelta(days=30)).isoformat(), delivery_terms="FOB")
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    assert accepted["snapshot"]["unit_price"] == "2.031"
    assert accepted["saleor_input"]["lines"][0]["price"] == "2.031"


def test_only_one_quote_can_be_awarded_for_an_rfq(db):
    rfq, quote_x, quote_y = seed_two_quotes(db)
    accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_y,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    with pytest.raises(ValueError, match="not open"):
        accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_x,
            buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    assert db.execute("SELECT count(*) FROM impex_supplier_quote WHERE rfq_id=%s AND status='accepted'",
        (rfq,)).fetchone()[0] == 1
    assert db.execute("SELECT status FROM impex_rfq WHERE id=%s", (rfq,)).fetchone()[0] == "awarded"


def test_closed_rfq_rejects_new_supplier_quotes(db):
    offer = create_supplier_offer(db, supplier_business_id="supplier-x", product_id="cotton-towel",
        saleor_variant_id="variant-x", saleor_warehouse_id="warehouse-x", sku="TOWEL-X",
        currency="USD", unit_price=Decimal("2.10"), unit="piece", min_quantity=10)
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=20,
        unit="piece", target_supplier_ids=["supplier-x"], destination_country="CH")
    db.execute("UPDATE impex_rfq SET status='closed' WHERE id=%s", (rfq,))
    with pytest.raises(ValueError, match="not open"):
        submit_quote(db, supplier_business_id="supplier-x", rfq_id=rfq, offer_id=offer,
            unit_price=Decimal("2.10"), currency="USD", unit="piece", quantity=20,
            validity_date=(date.today() + timedelta(days=30)).isoformat(), delivery_terms="FOB")


def test_expired_quote_cannot_be_accepted(db):
    offer = create_supplier_offer(db, supplier_business_id="supplier-x", product_id="cotton-towel",
        saleor_variant_id="variant-x", saleor_warehouse_id="warehouse-x", sku="TOWEL-X",
        currency="USD", unit_price=Decimal("2.10"), unit="piece", min_quantity=10)
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=20,
        unit="piece", target_supplier_ids=["supplier-x"], destination_country="CH")
    # Seed a legacy/imported expired quote directly. The public submission path
    # correctly rejects past validity dates and quote items are immutable afterwards.
    rfq_item_id = db.execute("SELECT id FROM impex_rfq_item WHERE rfq_id=%s", (rfq,)).fetchone()[0]
    listing_id, offer_price_id = db.execute(
        "SELECT l.id,p.id FROM impex_supplier_listing l JOIN impex_offer_price p ON p.supplier_listing_id=l.id WHERE p.id=%s",
        (offer,)).fetchone()
    quote = uuid4().hex
    quote_item = uuid4().hex
    db.execute("INSERT INTO impex_supplier_quote (id,rfq_id,supplier_business_id,status) VALUES (%s,%s,'supplier-x','submitted')",
        (quote, rfq))
    db.execute("""INSERT INTO impex_supplier_quote_item
        (id,quote_id,rfq_item_id,supplier_listing_id,offer_price_id,currency,unit_price,unit,quantity,validity_date,delivery_terms)
        VALUES (%s,%s,%s,%s,%s,'USD',2.10,'piece',20,%s,'FOB')""",
        (quote_item, quote, rfq_item_id, listing_id, offer_price_id, date.today() - timedelta(days=1)))
    with pytest.raises(ValueError, match="expired"):
        accept_quote(db, buyer_business_id="buyer-a", quote_id=quote,
            buyer_email="buyer@example.test", saleor_channel_id="channel-id")


def test_supplier_and_buyer_reuse_the_same_canonical_business_table(db):
    business_rows = db.execute(
        "SELECT id FROM impex_buyer_business WHERE id IN ('buyer-a','supplier-x') ORDER BY id"
    ).fetchall()
    assert business_rows == [("buyer-a",), ("supplier-x",)]
    assert db.execute("SELECT to_regclass('public.impex_poc_supplier_business')").fetchone()[0] is None


def test_saleor_order_create_is_not_retried_after_ambiguous_failure(db):
    _, _, quote = seed_two_quotes(db)
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")

    class TimeoutSaleor:
        calls = 0
        def create_draft_order(self, **kwargs):
            self.calls += 1
            raise TimeoutError("response lost after request")

    saleor = TimeoutSaleor()
    with pytest.raises(SaleorOrderReconciliationRequired):
        create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    row = db.execute("SELECT status,external_reference FROM impex_trade_order WHERE trade_order_group_id=%s",
        (accepted["trade_order_group_id"],)).fetchone()
    assert row == ("reconciliation_required",
        f"impex:{accepted['trade_order_group_id']}:{accepted['supplier_business_id']}")
    with pytest.raises(SaleorOrderReconciliationRequired):
        create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    assert saleor.calls == 1


def test_saleor_order_create_success_is_idempotent_on_local_retry(db):
    _, _, quote = seed_two_quotes(db)
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")

    class CountingSaleor:
        calls = 0
        def create_draft_order(self, **kwargs):
            self.calls += 1
            assert kwargs["external_reference"] == (
                f"impex:{accepted['trade_order_group_id']}:{accepted['supplier_business_id']}")
            return {"id": "saleor-order-once"}

    saleor = CountingSaleor()
    first = create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    second = create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    assert first == second == "saleor-order-once"
    assert saleor.calls == 1


def test_rfq_invitation_is_a_canonical_workflow_entity(db):
    rfq = create_rfq(db, buyer_business_id="buyer-a", product_id="cotton-towel", quantity=25,
        unit="piece", target_supplier_ids=["supplier-x"], destination_country="CH")
    assert db.execute(
        "SELECT response_status FROM impex_rfq_invitation WHERE rfq_id=%s AND supplier_business_id='supplier-x'",
        (rfq,)).fetchone() == ("invited",)
