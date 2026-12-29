import hashlib
import hmac
import json

import pytest

from poc.saleor.webhooks import parse_event, verify_legacy_hmac


def test_legacy_hmac_signature_matches_raw_body():
    body = b'{"event":"ORDER_CREATED","data":{"id":"order-1"}}'
    secret = "poc-only-secret"
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_legacy_hmac(body, signature, secret)
    assert not verify_legacy_hmac(body + b" ", signature, secret)


def test_invalid_payload_rejected():
    with pytest.raises(ValueError):
        parse_event(b'{"data":{}}')
