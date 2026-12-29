""""Webhook verification and idempotent event intake primitives."""
from __future__ import annotations
import base64, hashlib, hmac, json
from typing import Any
from psycopg import Connection

def verify_legacy_hmac(raw_body: bytes, signature: str, secret: str) -> bool:
    """Deprecated Saleor secretKey/HMAC mode for controlled tests only.
    Production should use Saleor's detached JWS/RS256 + JWKS verification.
    """
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()
    return any(hmac.compare_digest(signature, candidate) for candidate in
               (digest.hex(), base64.b64encode(digest).decode()))

def parse_event(raw_body: bytes) -> dict[str, Any]:
    payload = json.loads(raw_body)
    if not isinstance(payload, dict) or not payload.get("event"):
        raise ValueError("Webhook payload must be an object with an event field")
    return payload

def record_event_once(conn: Connection, raw_body: bytes) -> bool:
    """Persist a webhook once by raw-payload digest; process asynchronously later."""
    payload = parse_event(raw_body)
    data = payload.get("data") or {}
    obj = data.get("object") or data.get("order") or data.get("fulfillment") or {}
    object_id = str(obj.get("id") or payload.get("id") or "unknown")
    event_key = hashlib.sha256(raw_body).hexdigest()
    result = conn.execute(
        """INSERT INTO impex_saleor_webhook_event
        (id,event_key,event_type,saleor_object_id,payload)
        VALUES (%s,%s,%s,%s,%s::jsonb)
        ON CONFLICT (event_key) DO NOTHING RETURNING id""",
        (event_key,event_key,str(payload["event"]),object_id,json.dumps(payload)),
    ).fetchone()
    return result is not None
