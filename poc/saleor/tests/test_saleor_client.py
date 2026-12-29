from poc.saleor.client import SaleorClient


class FakeClient(SaleorClient):
    def __init__(self):
        self.calls = []

    def execute(self, query, variables=None):
        self.calls.append((query, variables))
        return {"draftOrderCreate": {"order": {"id": "saleor-draft-1", "number": "1001"}, "errors": []}}


def test_negotiated_price_passed_as_saleor_order_line_price():
    client = FakeClient()
    result = client.create_draft_order(
        channel_id="channel-1",buyer_email="buyer@example.test",
        lines=[{"variantId":"variant-1","quantity":250,"price":"2.35"}],
        impex_group_id="group-1",impex_quote_id="quote-1",
    )
    assert result["id"] == "saleor-draft-1"
    variables = client.calls[0][1]
    assert variables["input"]["lines"][0]["price"] == "2.35"
    assert variables["input"]["externalReference"] == "impex:group-1"
    assert {"key":"impex_supplier_quote_id","value":"quote-1"} in variables["input"]["metadata"]
