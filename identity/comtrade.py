from __future__ import annotations

import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class ComtradeUnavailable(RuntimeError):
    pass


class ComtradeRateLimited(RuntimeError):
    pass


class ComtradeAuthenticationError(RuntimeError):
    pass


class ComtradeQueryError(ValueError):
    pass


BASE_URL="https://comtradeapi.un.org"


def _require_commercial_permission():
    from .provider_registry import is_provider_active
    if not is_provider_active("un_comtrade"):
        raise ComtradeUnavailable(
            "UN Comtrade is disabled for customer-facing use until written redistribution permission is recorded and the provider is explicitly enabled."
        )


def _request_json(url, api_key=None):
    headers={"Accept":"application/json","User-Agent":"IMPEX-Trade-Intelligence/1.0"}
    if api_key:
        headers["Ocp-Apim-Subscription-Key"]=api_key
    request=Request(url,headers=headers)
    try:
        with urlopen(request,timeout=12) as response:
            payload=json.loads(response.read(4_000_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code==429:
            raise ComtradeRateLimited("UN Comtrade rate limit reached; retry later.") from exc
        if exc.code in (401,403):
            raise ComtradeAuthenticationError("UN Comtrade API key was rejected.") from exc
        if exc.code in (400,404,422):
            raise ComtradeQueryError("UN Comtrade rejected the query parameters.") from exc
        raise ComtradeUnavailable("UN Comtrade returned a server error.") from exc
    except (URLError,TimeoutError,OSError,UnicodeDecodeError,json.JSONDecodeError) as exc:
        raise ComtradeUnavailable("UN Comtrade is temporarily unavailable.") from exc
    if not isinstance(payload,dict) or not isinstance(payload.get("data",payload.get("results")),list):
        raise ComtradeUnavailable("UN Comtrade returned an unexpected response.")
    if payload.get("error"):
        raise ComtradeQueryError(str(payload["error"])[:500])
    return payload


def fetch_trade_records(*, reporter_code, partner_code, flow_code, hs_code, periods):
    """Fetch annual merchandise statistics only after commercial permission is recorded."""
    _require_commercial_permission()
    api_key=os.getenv("UN_COMTRADE_API_KEY","").strip()
    records=[]
    elapsed=[]
    request_urls_by_period={}
    if api_key:
        params={
            "reporterCode":str(reporter_code),"partnerCode":str(partner_code),
            "cmdCode":hs_code,"flowCode":flow_code,"period":",".join(periods),
            "maxRecords":"100000",
        }
        url=f"{BASE_URL}/data/v1/get/C/A/HS?{urlencode(params)}"
        payload=_request_json(url,api_key)
        records.extend(payload["data"])
        request_urls_by_period={period:url for period in periods}
        elapsed.append(payload.get("elapsedTime"))
        mode="registered_data_api"
        truncated=len(records)>=100000
        limit_per_period=100000
    else:
        mode="public_preview"
        truncated=False
        limit_per_period=500
        for index,period in enumerate(periods):
            if index:
                time.sleep(1.05)  # public preview fair-use rate: one request per second
            params={
                "reporterCode":str(reporter_code),"partnerCode":str(partner_code),
                "cmdCode":hs_code,"flowCode":flow_code,"period":period,
            }
            url=f"{BASE_URL}/public/v1/preview/C/A/HS?{urlencode(params)}"
            payload=_request_json(url)
            request_urls_by_period[period]=url
            period_records=payload["data"]
            records.extend(period_records)
            elapsed.append(payload.get("elapsedTime"))
            if len(period_records)>=500:
                truncated=True
    return {
        "records":records,
        "metadata":{
            "provider":"UN Comtrade","provider_mode":mode,
            "periods":periods,"record_count":len(records),
            "limit_per_period":limit_per_period,"truncated":truncated,
            "elapsed_time":elapsed,"source_url":"https://comtrade.un.org/data/",
            "request_urls_by_period":request_urls_by_period,
        },
    }



def fetch_reporter_reference():
    """Fetch the official UN Comtrade country/area reporter reference table after permission review."""
    _require_commercial_permission()
    url="https://comtradeapi.un.org/files/v1/app/reference/Reporters.json"
    payload=_request_json(url)
    return {
        "records":payload["results"],
        "metadata":{
            "provider":"UN Comtrade reference tables",
            "source_url":url,
            "record_count":len(payload["results"]),
        },
    }


def fetch_partner_reference():
    """Fetch the official UN Comtrade partner-area reference table after permission review."""
    _require_commercial_permission()
    url="https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json"
    payload=_request_json(url)
    return {
        "records":payload["results"],
        "metadata":{
            "provider":"UN Comtrade reference tables",
            "source_url":url,
            "record_count":len(payload["results"]),
        },
    }
