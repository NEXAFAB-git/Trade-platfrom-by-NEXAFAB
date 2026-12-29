import json
import pytest

from poc.saleor.webhooks import parse_event, record_event_once


def test_valid_webhook_payload_is_parsed():
    payload = parse_event(b'{"event":"ORDER_CREATED","data":{"object":{"id":"saleor-order-1"}}}')
    assert payload["event"] == "ORDER_CREATED"
    assert payload["data"]["object"]["id"] == "saleor-order-1"


@pytest.mark.parametrize("body", [b'{"data":{}}', b"[]", b"not-json"])
def test_invalid_payload_rejected(body):
    with pytest.raises(ValueError):
        parse_event(body)


def test_webhook_duplicate_delivery_is_idempotent(db):
    body = json.dumps(
        {"event": "ORDER_CREATED", "data": {"object": {"id": "saleor-order-1"}}},
        separators=(",", ":"),
    ).encode()
    assert record_event_once(db, body) is True
    assert record_event_once(db, body) is False
    assert db.execute("SELECT count(*) FROM impex_saleor_webhook_event").fetchone()[0] == 1
