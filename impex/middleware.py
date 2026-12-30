from __future__ import annotations

import re
import uuid
from contextvars import ContextVar

_request_id=ContextVar("impex_request_id",default="-")
_REQUEST_ID_RE=re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def current_request_id():
    return _request_id.get()


class RequestIdMiddleware:
    """Attach a safe request ID to each response and structured log record."""

    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        supplied=request.headers.get("X-Request-ID","")
        request_id=supplied if _REQUEST_ID_RE.fullmatch(supplied) else uuid.uuid4().hex
        token=_request_id.set(request_id)
        request.request_id=request_id
        try:
            response=self.get_response(request)
            response["X-Request-ID"]=request_id
            return response
        finally:
            _request_id.reset(token)
