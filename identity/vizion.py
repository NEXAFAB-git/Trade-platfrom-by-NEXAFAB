from __future__ import annotations

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE_URL="https://prod.vizionapi.com"


class VizionUnavailable(RuntimeError):
    pass


class VizionRateLimited(RuntimeError):
    pass


class VizionAuthenticationError(RuntimeError):
    pass


class VizionQueryError(ValueError):
    pass


def create_container_reference(*,container_id,carrier_code,callback_url):
    api_key=os.getenv("VIZION_API_KEY","").strip()
    if not api_key:
        raise VizionAuthenticationError("Vizion API key is not configured.")
    body=json.dumps({
        "container_id":container_id,
        "carrier_code":carrier_code,
        "callback_url":callback_url,
    }).encode("utf-8")
    request=Request(
        f"{BASE_URL}/references",data=body,method="POST",
        headers={"X-API-Key":api_key,"Content-Type":"application/json","Accept":"application/json",
                 "User-Agent":"IMPEX-Shipment-Tracking/1.0"})
    try:
        with urlopen(request,timeout=15) as response:
            payload=json.loads(response.read(2_000_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code==429:
            raise VizionRateLimited("Vizion API rate limit reached; retry later.") from exc
        if exc.code in (401,403):
            raise VizionAuthenticationError("Vizion API credentials were rejected.") from exc
        if exc.code in (400,404,422):
            raise VizionQueryError("Vizion rejected the shipment tracking reference.") from exc
        raise VizionUnavailable("Vizion returned a server error.") from exc
    except (URLError,TimeoutError,OSError,UnicodeDecodeError,json.JSONDecodeError) as exc:
        raise VizionUnavailable("Vizion is temporarily unavailable.") from exc
    if not isinstance(payload,dict):
        raise VizionUnavailable("Vizion returned an unexpected response.")
    reference=payload.get("reference") or payload
    if not isinstance(reference,dict) or not isinstance(reference.get("id"),str):
        raise VizionUnavailable("Vizion response did not contain a tracking reference ID.")
    return {
        "reference_id":reference["id"],
        "organization_id":reference.get("organization_id"),
        "metadata":{
            key:value for key,value in reference.items()
            if key not in {"callback_url","id","organization_id"}
        }
    }
