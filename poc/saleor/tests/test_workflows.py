"""PostgreSQL-backed integration tests. Uses synthetic actors only."""
import os
from decimal import Decimal

import psycopg
import pytest

from poc.saleor.workflows import (
    accept_quote, create_rfq, create_supplier_offer, list_supplier_quotes, submit_quote,
)

DATABASE_URL = os.environ.get("DATABASE_URL")


@pytest.fixture()
def db():
    if not DATABASE_URL:
        pytest.skip("Set DATABASE_URL to a disposable PostgreSQL database")
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute("TRUNCATE impex_trade_order, impex_trade_order_group, impex_supplier_quote, "
                     "impex_rfq_target, impex_rfq_item, impex_rfq, impex_supplier_offer, "
                     "impex_product, impex_buyer_membership, impex_buyer_business, impex_user "
                     "CASCADE")
        conn.execute("""INSERT INTO impex_buyer_business
            (id,name,country_code,status,created_by_actor_id)
            VALUES ('buyer-a','Buyer A','PK','active','test'),
                   ('supplier-x','Supplier X','PK','active','test'),
                   ('supplier-y','Supplier Y','TR','active','test')""")
        conn.execute("""INSERT INTO impex_product (id,name)
            VALUES ('cotton-towel','Cotton towel')""")
        yield conn


def test_two_suppliers_quote_same_rfq_and_buyer_accepts_one(db):
    offer_x = create_supplier_offer(
        db,supplier_business_id="supplier-x",product_id="cotton-towel",
        saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",
        sku="TOWEL-X",currency="USD",unit_price=Decimal("2.10"),unit="piece",min_quantity=100,
    )
    offer_y = create_supplier_offer(
        db,supplier_business_id="supplier-y",product_id="cotton-towel",
        saleor_variant_id="variant-y",saleor_warehouse_id="warehouse-y",
        sku="TOWEL-Y",currency="USD",unit_price=Decimal("2.05"),unit="piece",min_quantity=100,
    )
    rfq = create_rfq(
        db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=500,
        unit="piece",target_supplier_ids=["supplier-x","supplier-y"],destination_country="CH",
    )
    qx = submit_quote(
        db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer_x,
        unit_price=Decimal("2.08"),currency="USD",unit="piece",quantity=500,
        validity_date="2027-01-31",delivery_terms="FOB Karachi",
    )
    qy = submit_quote(
        db,supplier_business_id="supplier-y",rfq_id=rfq,offer_id=offer_y,
        unit_price=Decimal("2.03"),currency="USD",unit="piece",quantity=500,
        validity_date="2027-01-31",delivery_terms="CIF Basel",
    )
    assert len(list_supplier_quotes(db,supplier_business_id="supplier-x",rfq_id=rfq)) == 1
    assert [q["id"] for q in list_supplier_quotes(db,supplier_business_id="supplier-x",rfq_id=rfq)] == [qx]
    assert [q["id"] for q in list_supplier_quotes(db,supplier_business_id="supplier-y",rfq_id=rfq)] == [qy]
    accepted = accept_quote(
        db,buyer_business_id="buyer-a",quote_id=qy,buyer_email="buyer@example.test",
        saleor_channel_id="channel-id",
    )
    assert accepted["snapshot"]["supplier_business_id"] == "supplier-y"
    assert accepted["snapshot"]["unit_price"] == "2.03"
    assert accepted["saleor_input"]["lines"][0]["price"] == "2.03"
    assert accepted["saleor_input"]["lines"][0]["variantId"] == "variant-y"
    assert accepted["saleor_warehouse_id"] == "warehouse-y"
    statuses = dict(db.execute("SELECT id,status FROM impex_supplier_quote").fetchall())
    assert statuses[qy] == "accepted"
    assert statuses[qx] == "not_selected"


def test_supplier_cannot_submit_quote_for_another_supplier_offer(db):
    offer_y = create_supplier_offer(
        db,supplier_business_id="supplier-y",product_id="cotton-towel",
        saleor_variant_id="variant-y",saleor_warehouse_id="warehouse-y",
        sku="TOWEL-Y",currency="USD",unit_price=Decimal("2.05"),unit="piece",min_quantity=10,
    )
    rfq = create_rfq(
        db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=50,
        unit="piece",target_supplier_ids=["supplier-x","supplier-y"],destination_country="CH",
    )
    with pytest.raises(PermissionError):
        submit_quote(
            db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer_y,
            unit_price=Decimal("2.00"),currency="USD",unit="piece",quantity=50,
            validity_date="2027-01-31",delivery_terms="EXW",
        )


def test_quote_acceptance_is_scoped_to_buyer_business(db):
    offer = create_supplier_offer(
        db,supplier_business_id="supplier-x",product_id="cotton-towel",
        saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",
        sku="TOWEL-X",currency="USD",unit_price=Decimal("2.10"),unit="piece",min_quantity=10,
    )
    rfq = create_rfq(
        db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=20,
        unit="piece",target_supplier_ids=["supplier-x"],destination_country="CH",
    )
    quote = submit_quote(
        db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer,
        unit_price=Decimal("2.10"),currency="USD",unit="piece",quantity=20,
        validity_date="2027-01-31",delivery_terms="FOB",
    )
    with pytest.raises(LookupError):
        accept_quote(
            db,buyer_business_id="buyer-b",quote_id=quote,
            buyer_email="other@example.test",saleor_channel_id="channel-id",
        )


def test_quote_terms_cannot_be_silently_changed_after_acceptance(db):
    offer = create_supplier_offer(
        db,supplier_business_id="supplier-x",product_id="cotton-towel",
        saleor_variant_id="variant-x",saleor_warehouse_id="warehouse-x",
        sku="TOWEL-X",currency="USD",unit_price=Decimal("2.10"),unit="piece",min_quantity=10,
    )
    rfq = create_rfq(
        db,buyer_business_id="buyer-a",product_id="cotton-towel",quantity=20,
        unit="piece",target_supplier_ids=["supplier-x"],destination_country="CH",
    )
    quote = submit_quote(
        db,supplier_business_id="supplier-x",rfq_id=rfq,offer_id=offer,
        unit_price=Decimal("2.10"),currency="USD",unit="piece",quantity=20,
        validity_date="2027-01-31",delivery_terms="FOB",
    )
    accepted = accept_quote(
        db,buyer_business_id="buyer-a",quote_id=quote,
        buyer_email="buyer@example.test",saleor_channel_id="channel-id",
    )
    before = accepted["snapshot"].copy()
    db.execute("UPDATE impex_supplier_quote SET unit_price=99 WHERE id=%s", (quote,))
    stored = db.execute(
        "SELECT accepted_quote_snapshot FROM impex_trade_order_group WHERE id=%s",
        (accepted["trade_order_group_id"],),
    ).fetchone()[0]
    assert stored["unit_price"] == before["unit_price"] == "2.10"
