"""Saleor webhook parsing and durable idempotent intake primitives."""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from psycopg import Connection


def parse_event(raw_body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Webhook body must contain valid JSON") from exc
    if not isinstance(payload, dict) or not payload.get("event"):
        raise ValueError("Webhook payload must be an object with an event field")
    return payload


def record_event_once(conn: Connection, raw_body: bytes) -> bool:
    """Persist one byte-identical delivery; authentication and async processing are separate."""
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
        (str(uuid.uuid4()),event_key,str(payload["event"]),object_id,json.dumps(payload)),
    ).fetchone()
    return result is not None
