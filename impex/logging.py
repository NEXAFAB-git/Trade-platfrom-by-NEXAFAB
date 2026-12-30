from __future__ import annotations

import json
import logging
from datetime import datetime,timezone


class JsonLogFormatter(logging.Formatter):
    """Small dependency-free JSON formatter; deliberately excludes request bodies and headers."""

    def format(self,record):
        from .middleware import current_request_id
        payload={
            "timestamp":datetime.fromtimestamp(record.created,timezone.utc).isoformat(),
            "level":record.levelname,
            "logger":record.name,
            "message":record.getMessage(),
            "request_id":current_request_id(),
        }
        for field in ("method","route","status_code","duration_ms"):
            if hasattr(record,field):
                payload[field]=getattr(record,field)
        if record.exc_info:
            payload["exception"]=self.formatException(record.exc_info)
        return json.dumps(payload,separators=(",",":"),ensure_ascii=False)
