""""PostgreSQL-backed integration tests. Synthetic actors only."""
from decimal import Decimal
from datetime import date, timedelta
from poc.saleor.workflows import (
 accept_quote, create_rfq, create_supplier_offer, list_supplier_quotes,
 submit_quote, create_saleor_order_for_accepted_quote,
)

def seed_two_quotes(db):
    ox = create_supplier_offer(db,supplier_business_id="supplier-x",product_id="cotton-towel",
      saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",sku="TOWEL-X",
      currency="USD",unit_price=Decimal("2.10"),unit="piece",min_quantity=100)
    oy = create_supplier_offer(db,supplier_business_id="supplier-y",product_id="cotton-towel",
      saleor_variant_id="variant-y",saleor_warehouse_id="warehouse-y",sku="TOWEL-Y",
      currency="USD",unit_price=Decimal("2.05"),unit="piece",min_quantity=100)
    rfq = create_rfq(db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=500,
      unit="piece",target_supplier_ids=["supplier-x","supplier-y"],destination_country="CH")
    qx = submit_quote(db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=ox,
      unit_price=Decimal("2.08"),currency="USD",unit="piece",quantity=500,
      validity_date=(date.today() + timedelta(days=30)).isoformat(),delivery_terms="FOB Karachi")
    qy = submit_quote(db,supplier_business_id="supplier-y",rfq_id=rfq,offer_id=oy,
      unit_price=Decimal("2.03"),currency="USD",unit="piece",quantity=500,
      validity_date=(date.today() + timedelta(days=30)).isoformat(),delivery_terms="CIF Basel")
    return rfq,qx,qy

def test_two_suppliers_quote_same_rfq_and_buyer_accepts_one(db):
    rfq,qx,qy = seed_two_quotes(db)
    supplier_x_quotes = list_supplier_quotes(db,supplier_business_id="supplier-x",rfq_id=rfq)
    supplier_y_quotes = list_supplier_quotes(db,supplier_business_id="supplier-y",rfq_id=rfq)
    assert [q["id"] for q in supplier_x_quotes] == [qx]
    assert [q["id"] for q in supplier_y_quotes] == [qy]
    assert supplier_x_quotes[0]["unit_price"] == "2.08"
    assert supplier_y_quotes[0]["unit_price"] == "2.03"
    accepted = accept_quote(db,buyer_business_id="buyer-a",quote_id=qy,
      buyer_email="buyer@example.test",saleor_channel_id="channel-id")
    assert accepted["snapshot"]["supplier_business_id"] == "supplier-y"
    assert accepted["snapshot"]["unit_price"] == "2.03"
    assert accepted["saleor_input"]["lines"][0] == {
      "variantId":"variant-y","quantity":500,"price":"2.03"}
    assert accepted["saleor_warehouse_id"] == "warehouse-y"
    statuses = dict(db.execute("SELECT id,status FROM impex_supplier_quote").fetchall())
    assert statuses == {qx:"not_selected",qy:"accepted"}

def test_supplier_cannot_submit_quote_for_another_supplier_offer(db):
    offer = create_supplier_offer(db,supplier_business_id="supplier-y",product_id="cotton-towel",
      saleor_variant_id="variant-y",saleor_warehouse_id="warehouse-y",sku="TOWEL-Y",
      currency="USD",unit_price=Decimal("2.05"),unit="piece",min_quantity=10)
    rfq = create_rfq(db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=50,
      unit="piece",target_supplier_ids=["supplier-x","supplier-y"],destination_country="CH")
    import pytest
    with pytest.raises(PermissionError):
      submit_quote(db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer,
        unit_price=Decimal("2.00"),currency="USD",unit="piece",quantity=50,
        validity_date=(date.today() + timedelta(days=30)).isoformat(),delivery_terms="EXW")

def test_quote_acceptance_is_scoped_to_buyer_business(db):
    import pytest
    offer = create_supplier_offer(db,supplier_business_id="supplier-x",product_id="cotton-towel",
      saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",sku="TOWEL-X",
      currency="USD",unit_price=Decimal("2.10"),unit="piece",min_quantity=10)
    rfq = create_rfq(db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=20,
      unit="piece",target_supplier_ids=["supplier-x"],destination_country="CH")
    quote = submit_quote(db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer,
      unit_price=Decimal("2.10"),currency="USD",unit="piece",quantity=20,
      validity_date=(date.today() + timedelta(days=30)).isoformat(),delivery_terms="FOB")
    with pytest.raises(LookupError):
      accept_quote(db,buyer_business_id="buyer-b",quote_id=quote,
        buyer_email="other@example.test",saleor_channel_id="channel-id")

def test_accepted_quote_snapshot_is_immutable(db):
    offer = create_supplier_offer(db,supplier_business_id="supplier-x",product_id="cotton-towel",
      saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",sku="TOWEL-X",
      currency="USD",unit_price=Decimal("2.10"),unit="piece",min_quantity=10)
    rfq = create_rfq(db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=20,
      unit="piece",target_supplier_ids=["supplier-x"],destination_country="CH")
    quote = submit_quote(db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer,
      unit_price=Decimal("2.10"),currency="USD",unit="piece",quantity=20,
      validity_date=(date.today() + timedelta(days=30)).isoformat(),delivery_terms="FOB")
    accepted = accept_quote(db,buyer_business_id="buyer-a",quote_id=quote,
      buyer_email="buyer@example.test",saleor_channel_id="channel-id")
    db.execute("UPDATE impex_supplier_quote SET unit_price=99 WHERE id=%s",(quote,))
    snapshot = db.execute("SELECT accepted_quote_snapshot FROM impex_trade_order_group WHERE id=%s",
      (accepted["trade_order_group_id"],)).fetchone()[0]
    assert snapshot["unit_price"] == "2.10"

def test_saleor_order_mapping_retains_supplier_and_warehouse(db):
    _,_,quote = seed_two_quotes(db)
    accepted = accept_quote(db,buyer_business_id="buyer-a",quote_id=quote,
      buyer_email="buyer@example.test",saleor_channel_id="channel-id")
    class FakeSaleor:
      def create_draft_order(self, **kwargs):
        assert kwargs["lines"][0]["price"] == "2.03"
        return {"id":"saleor-order-y","number":"1002"}
    from poc.saleor.workflows import create_saleor_order_for_accepted_quote
    order_id = create_saleor_order_for_accepted_quote(db,accepted=accepted,saleor_client=FakeSaleor())
    row = db.execute("SELECT supplier_business_id,saleor_warehouse_id,status FROM impex_trade_order WHERE saleor_order_id=%s",
      (order_id,)).fetchone()
    assert row == ("supplier-y","warehouse-y","draft")
    assert db.execute("SELECT status FROM impex_trade_order_group WHERE id=%s",
      (accepted["trade_order_group_id"],)).fetchone()[0] == "saleor_draft_created"


def test_supplier_unit_price_can_use_precision_beyond_currency_minor_units(db):
    offer = create_supplier_offer(db,supplier_business_id="supplier-x",product_id="cotton-towel",
      saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",sku="TOWEL-PRECISE",
      currency="USD",unit_price=Decimal("2.031"),unit="piece",min_quantity=10)
    rfq = create_rfq(db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=20,
      unit="piece",target_supplier_ids=["supplier-x"],destination_country="CH")
    quote = submit_quote(db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer,
      unit_price=Decimal("2.031"),currency="USD",unit="piece",quantity=20,
      validity_date=(date.today() + timedelta(days=30)).isoformat(),delivery_terms="FOB")
    accepted = accept_quote(db,buyer_business_id="buyer-a",quote_id=quote,
      buyer_email="buyer@example.test",saleor_channel_id="channel-id")
    assert accepted["snapshot"]["unit_price"] == "2.031"
    assert accepted["saleor_input"]["lines"][0]["price"] == "2.031"



def test_only_one_quote_can_be_awarded_for_an_rfq(db):
    import pytest
    rfq, quote_x, quote_y = seed_two_quotes(db)
    accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_y,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    with pytest.raises(ValueError, match="not open"):
        accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_x,
            buyer_email="buyer@example.test", saleor_channel_id="channel-id")
    assert db.execute(
        "SELECT count(*) FROM impex_supplier_quote WHERE rfq_id=%s AND status='accepted'",
        (rfq,),
    ).fetchone()[0] == 1
    assert db.execute("SELECT status FROM impex_rfq WHERE id=%s", (rfq,)).fetchone()[0] == "awarded"


def test_closed_rfq_rejects_new_supplier_quotes(db):
    import pytest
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
    import pytest
    _, _, quote_id = seed_two_quotes(db)
    db.execute("UPDATE impex_supplier_quote SET validity_date=%s WHERE id=%s",
        (date.today() - timedelta(days=1), quote_id))
    with pytest.raises(ValueError, match="expired"):
        accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_id,
            buyer_email="buyer@example.test", saleor_channel_id="channel-id")


def test_supplier_fixtures_are_not_misrepresented_as_buyer_businesses(db):
    supplier = db.execute(
        "SELECT id FROM impex_poc_supplier_business WHERE id='supplier-x'"
    ).fetchone()
    legacy_buyer = db.execute(
        "SELECT id FROM impex_buyer_business WHERE id='supplier-x'"
    ).fetchone()
    assert supplier == ("supplier-x",)
    assert legacy_buyer is None


def test_saleor_order_create_is_not_retried_after_ambiguous_failure(db):
    import pytest
    from poc.saleor.workflows import (
        SaleorOrderReconciliationRequired, create_saleor_order_for_accepted_quote,
    )
    _, _, quote_id = seed_two_quotes(db)
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_id,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")

    class TimeoutSaleor:
        calls = 0
        def create_draft_order(self, **kwargs):
            self.calls += 1
            raise TimeoutError("response lost after request")

    saleor = TimeoutSaleor()
    with pytest.raises(SaleorOrderReconciliationRequired):
        create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    assert saleor.calls == 1
    assert db.execute(
        "SELECT status,external_reference FROM impex_trade_order WHERE trade_order_group_id=%s",
        (accepted["trade_order_group_id"],),
    ).fetchone() == (
        "reconciliation_required",
        f"impex:{accepted['trade_order_group_id']}:{accepted['supplier_business_id']}",
    )
    with pytest.raises(SaleorOrderReconciliationRequired):
        create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    assert saleor.calls == 1


def test_saleor_order_create_success_is_idempotent_on_local_retry(db):
    from poc.saleor.workflows import create_saleor_order_for_accepted_quote
    _, _, quote_id = seed_two_quotes(db)
    accepted = accept_quote(db, buyer_business_id="buyer-a", quote_id=quote_id,
        buyer_email="buyer@example.test", saleor_channel_id="channel-id")

    class CountingSaleor:
        calls = 0
        def create_draft_order(self, **kwargs):
            self.calls += 1
            assert kwargs["external_reference"] == (
                f"impex:{accepted['trade_order_group_id']}:{accepted['supplier_business_id']}"
            )
            return {"id": "saleor-order-once"}

    saleor = CountingSaleor()
    first = create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    second = create_saleor_order_for_accepted_quote(db, accepted=accepted, saleor_client=saleor)
    assert first == second == "saleor-order-once"
    assert saleor.calls == 1
