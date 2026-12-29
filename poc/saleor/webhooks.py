"""Webhook verification and idempotent event intake primitives."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any


def verify_legacy_hmac(raw_body: bytes, signature: str, secret: str) -> bool:
    """Verify the deprecated Saleor secretKey/HMAC mode.

    Saleor 3.x can also sign webhooks with detached JWS/RS256. Production must
    use the documented JWS/JWKS verifier; this helper exists only for the
    explicit legacy-HMAC test mode and must not be treated as the default.
    """
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()
    candidates = {
        digest.hex(),
        base64.b64encode(digest).decode(),
    }
    return any(hmac.compare_digest(signature, item) for item in candidates)


def parse_event(raw_body: bytes) -> dict[str, Any]:
    payload = json.loads(raw_body)
    if not isinstance(payload, dict) or not payload.get("event"):
        raise ValueError("Webhook payload must be an object with an event field")
    return payload
