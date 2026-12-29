"""PostgreSQL fixture using only the canonical IMPEX migration chain."""
import os

import psycopg
import pytest


@pytest.fixture()
def db():
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("Set DATABASE_URL to a disposable PostgreSQL database")
    with psycopg.connect(database_url) as conn:
        conn.execute(
            """TRUNCATE impex_saleor_webhook_event, impex_trade_order,
            impex_trade_order_group, impex_supplier_quote_item, impex_supplier_quote,
            impex_rfq_invitation, impex_rfq_item, impex_rfq, impex_offer_price,
            impex_supplier_listing, impex_product, impex_buyer_business CASCADE"""
        )
        conn.execute(
            """INSERT INTO impex_buyer_business
            (id,name,country_code,status,created_by_actor_id)
            VALUES
            ('buyer-a','Buyer A','PK','active','test'),
            ('buyer-b','Buyer B','PK','active','test'),
            ('supplier-x','Supplier X','PK','active','test'),
            ('supplier-y','Supplier Y','TR','active','test')"""
        )
        conn.execute(
            "INSERT INTO impex_product (id,name) VALUES ('cotton-towel','Cotton towel')"
        )
        yield conn
        conn.rollback()
