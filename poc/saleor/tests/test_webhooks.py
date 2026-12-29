import pytest

from poc.saleor.webhooks import parse_event


def test_valid_webhook_payload_is_parsed():
    payload = parse_event(
        b'{"event":"ORDER_CREATED","data":{"object":{"id":"saleor-order-1"}}}'
    )
    assert payload["event"] == "ORDER_CREATED"
    assert payload["data"]["object"]["id"] == "saleor-order-1"


@pytest.mark.parametrize("body", [b'{"data":{}}', b"[]", b"not-json"])
def test_invalid_webhook_payload_is_rejected(body):
    with pytest.raises((ValueError, TypeError)):
        parse_event(body)
