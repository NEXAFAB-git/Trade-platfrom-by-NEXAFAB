"""Pure Saleor webhook payload parsing helper; not a production receiver."""
from __future__ import annotations

import json
from typing import Any


def parse_event(raw_body: bytes) -> dict[str, Any]:
    """Parse the event envelope without claiming authenticity or persistence."""
    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Webhook body must contain valid JSON") from exc
    if not isinstance(payload, dict) or not payload.get("event"):
        raise ValueError("Webhook payload must be an object with an event field")
    return payload
