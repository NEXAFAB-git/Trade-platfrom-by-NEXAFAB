from __future__ import annotations

import logging
import re
import time
import uuid
from contextvars import ContextVar

logger=logging.getLogger('impex.http')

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
        started=time.perf_counter()
        try:
            response=self.get_response(request)
            response["X-Request-ID"]=request_id
            route=getattr(getattr(request,"resolver_match",None),"route",None) or "unmatched"
            logger.info("http.request.completed",extra={
                "method":request.method,"route":route,"status_code":response.status_code,
                "duration_ms":round((time.perf_counter()-started)*1000,3)
            })
            return response
        except Exception:
            route=getattr(getattr(request,"resolver_match",None),"route",None) or "unmatched"
            logger.exception("http.request.failed",extra={
                "method":request.method,"route":route,
                "duration_ms":round((time.perf_counter()-started)*1000,3)
            })
            raise
        finally:
            _request_id.reset(token)
