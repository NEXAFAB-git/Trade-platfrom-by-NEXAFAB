"""Live integration checks against the pinned Saleor 3.23.56 service.

These tests are opt-in and run only in the isolated GitHub Actions Saleor job.
They create and fulfill one disposable order in the job's throwaway database.
"""
from __future__ import annotations

import os
import uuid
from decimal import Decimal

import httpx
import pytest

from poc.saleor.client import SaleorClient


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_SALEOR_LIVE_TESTS") != "1",
    reason="requires the isolated Saleor 3.23.56 integration service",
)


@pytest.fixture(scope="session")
def live_saleor_order() -> dict:
    endpoint = os.environ["SALEOR_GRAPHQL_URL"]
    token_response = httpx.post(
        endpoint,
        json={
            "query": """
              mutation TestAdminToken($email: String!, $password: String!) {
                tokenCreate(email: $email, password: $password) {
                  token
                  errors { field message }
                }
              }
            """,
            "variables": {"email": "admin@example.com", "password": "admin"},
        },
        timeout=30,
    )
    token_response.raise_for_status()
    token_payload = token_response.json()
    if token_payload.get("errors"):
        pytest.fail(f"Saleor tokenCreate GraphQL errors: {token_payload['errors']}")
    token_result = token_payload["data"]["tokenCreate"]
    if token_result.get("errors") or not token_result.get("token"):
        pytest.fail(f"Could not obtain disposable Saleor admin token: {token_result.get('errors')}")

    client = SaleorClient(endpoint=endpoint, token=token_result["token"])
    readiness = client.execute("""
      query ImpexLiveSaleorFixtures {
        shop { version }
        channels {
          id slug currencyCode isActive
        }
        warehouses(first: 20) {
          edges {
            node {
              id name
              stocks(first: 100) {
                edges {
                  node {
                    quantity quantityAllocated quantityReserved
                    productVariant { id }
                  }
                }
              }
            }
          }
        }
      }
    """)
    version = (readiness.get("shop") or {}).get("version")
    if version != "3.23.56":
        pytest.fail(f"Expected Saleor 3.23.56, got {version!r}")

    channels = [
        channel for channel in readiness["channels"]
        if channel["isActive"]
    ]
    if not channels:
        pytest.fail("Saleor populatedb did not create an active channel")
    channel = channels[0]

    stock_choice = None
    for warehouse_edge in readiness["warehouses"]["edges"]:
        warehouse = warehouse_edge["node"]
        for stock_edge in warehouse["stocks"]["edges"]:
            stock = stock_edge["node"]
            available = (
                stock["quantity"]
                - stock["quantityAllocated"]
                - stock["quantityReserved"]
            )
            if available >= 1:
                stock_choice = (stock["productVariant"]["id"], warehouse["id"])
                break
        if stock_choice:
            break
    if not stock_choice:
        pytest.fail("Saleor populatedb did not provide a variant with available warehouse stock")
    variant_id, warehouse_id = stock_choice

    negotiated_price = "17.43"
    group_id, quote_id = str(uuid.uuid4()), str(uuid.uuid4())
    external_reference = f"impex-live-test:{uuid.uuid4()}"
    order = client.create_draft_order(
        channel_id=channel["id"],
        buyer_email="impex-live-buyer@example.com",
        lines=[{
            "variantId": variant_id,
            "quantity": 1,
            "price": negotiated_price,
        }],
        impex_group_id=group_id,
        impex_quote_id=quote_id,
        external_reference=external_reference,
        billing_address={
            "firstName": "IMPEX",
            "lastName": "Integration Test",
            "streetAddress1": "1 Test Street",
            "city": "New York",
            "postalCode": "10001",
            "country": "US",
            "countryArea": "NY",
        },
    )
    return {
        "client": client,
        "order_id": order["id"],
        "variant_id": variant_id,
        "warehouse_id": warehouse_id,
        "negotiated_price": negotiated_price,
        "external_reference": external_reference,
    }


def test_saleor_preserves_negotiated_price_on_draft_order(live_saleor_order: dict) -> None:
    client: SaleorClient = live_saleor_order["client"]
    order = client.execute(
        """
        query VerifyNegotiatedDraftPrice($id: ID!) {
          order(id: $id) {
            id
            status
            externalReference
            lines {
              id
              quantity
              undiscountedUnitPrice { gross { amount currency } }
              isPriceOverridden
            }
          }
        }
        """,
        {"id": live_saleor_order["order_id"]},
    )["order"]

    assert order is not None
    assert order["status"] == "DRAFT"
    assert order["externalReference"] == live_saleor_order["external_reference"]
    assert len(order["lines"]) == 1
    line = order["lines"][0]
    assert line["quantity"] == 1
    assert Decimal(str(line["undiscountedUnitPrice"]["gross"]["amount"])) == Decimal(
        live_saleor_order["negotiated_price"]
    )
    assert line["isPriceOverridden"] is True


def create_dummy_saleor_payment(client: SaleorClient, order_id: str) -> dict:
    """Create a fully charged dummy transaction in disposable Saleor CI."""
    order = client.execute(
        """
        query GetOrderTotalForDummyPayment($id: ID!) {
          order(id: $id) {
            id
            total { gross { amount currency } }
          }
        }
        """,
        {"id": order_id},
    )["order"]
    if order is None:
        pytest.fail(f"Cannot create dummy payment: order {order_id} not found")

    total = order["total"]["gross"]
    amount = str(Decimal(str(total["amount"])))
    psp_reference = f"impex-ci:{uuid.uuid4()}"

    result = client.execute(
        """
        mutation CreateImpexDummyPayment(
          $id: ID!, $transaction: TransactionCreateInput!
        ) {
          transactionCreate(id: $id, transaction: $transaction) {
            transaction {
              id name message pspReference
              chargedAmount { amount currency }
              order { id }
            }
            errors { field message code }
          }
        }
        """,
        {
            "id": order_id,
            "transaction": {
                "name": "IMPEX CI Dummy Payment",
                "message": "Disposable CI test only. No real payment occurred.",
                "pspReference": psp_reference,
                "availableActions": [],
                "amountCharged": {
                    "amount": amount,
                    "currency": total["currency"],
                },
            },
        },
    )["transactionCreate"]

    if result["errors"]:
        pytest.fail(f"Saleor rejected dummy payment transaction: {result['errors']}")
    transaction = result["transaction"]
    if not transaction:
        pytest.fail("Saleor returned no dummy payment transaction")

    assert transaction["order"]["id"] == order_id
    assert transaction["pspReference"] == psp_reference
    assert transaction["chargedAmount"]["currency"] == total["currency"]
    assert Decimal(str(transaction["chargedAmount"]["amount"])) == Decimal(amount)

    payment_state = client.execute(
        """
        query VerifyImpexDummyPayment($id: ID!) {
          order(id: $id) {
            paymentStatus
            chargeStatus
            transactions {
              id pspReference
              chargedAmount { amount currency }
            }
          }
        }
        """,
        {"id": order_id},
    )["order"]
    if payment_state is None:
        pytest.fail("Could not retrieve order payment status after transaction")

    assert payment_state["paymentStatus"] == "FULLY_CHARGED", (
        f"Expected FULLY_CHARGED, got {payment_state['paymentStatus']}"
    )
    assert payment_state["chargeStatus"] == "FULL"
    assert any(
        item["id"] == transaction["id"]
        and item["pspReference"] == psp_reference
        for item in payment_state["transactions"]
    ), "Dummy transaction was not attached to the order"

    return transaction


def test_saleor_fulfills_from_the_selected_supplier_warehouse(live_saleor_order: dict) -> None:
    client: SaleorClient = live_saleor_order["client"]
    order_id = live_saleor_order["order_id"]

    # This transaction exists only in the disposable CI Saleor database.
    dummy_payment = create_dummy_saleor_payment(client, order_id)
    assert dummy_payment["order"]["id"] == order_id

    completed = client.execute(
        """
        mutation CompleteImpexDraft($id: ID!) {
          draftOrderComplete(id: $id) {
            order { id status lines { id quantity } }
            errors { field message code }
          }
        }
        """,
        {"id": order_id},
    )["draftOrderComplete"]
    if completed.get("errors") or not completed.get("order"):
        pytest.fail(f"Saleor could not complete disposable draft order: {completed.get('errors')}")
    order_line = completed["order"]["lines"][0]

    fulfilled = client.fulfill_order(
        order_id=order_id,
        lines=[{
            "orderLineId": order_line["id"],
            "stocks": [{
                "quantity": 1,
                "warehouse": live_saleor_order["warehouse_id"],
            }],
        }],
        notify_customer=False,
        allow_stock_to_be_exceeded=False,
    )
    assert fulfilled["id"] == order_id
    matching_fulfillments = [
        fulfillment for fulfillment in fulfilled["fulfillments"]
        if fulfillment.get("warehouse", {}).get("id") == live_saleor_order["warehouse_id"]
    ]
    assert matching_fulfillments, "Saleor did not report fulfillment from the selected warehouse"
    fulfilled_lines = [
        line
        for fulfillment in matching_fulfillments
        for line in fulfillment["lines"]
        if line["orderLine"]["id"] == order_line["id"]
    ]
    assert sum(line["quantity"] for line in fulfilled_lines) == 1
