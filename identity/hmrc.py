from __future__ import annotations

import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


BASE_URL = "https://api.uktradeinfo.com"
MAX_PAGES = 10
PAGE_SIZE = 40000


class HmrcUnavailable(RuntimeError):
    pass


class HmrcRateLimited(RuntimeError):
    pass


class HmrcQueryError(ValueError):
    pass


def _request_json(url: str) -> dict:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "IMPEX-Trade-Intelligence/1.0",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read(8_000_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 429:
            raise HmrcRateLimited("HMRC UK Trade Info rate limit reached; retry later.") from exc
        if exc.code in (400, 404, 422):
            raise HmrcQueryError("HMRC UK Trade Info rejected the query.") from exc
        raise HmrcUnavailable("HMRC UK Trade Info returned a server error.") from exc
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HmrcUnavailable("HMRC UK Trade Info is temporarily unavailable.") from exc
    if not isinstance(payload, dict):
        raise HmrcUnavailable("HMRC UK Trade Info returned an unexpected response.")
    return payload


def _odata_url(path: str, params: dict[str, str]) -> str:
    return f"{BASE_URL}/{path}?{urlencode(params)}"


def _validate_next_link(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != "api.uktradeinfo.com" or not parsed.path.startswith("/"):
        raise HmrcUnavailable("HMRC returned an unexpected pagination link.")


def _fetch_values(url: str) -> tuple[list[dict], bool]:
    values: list[dict] = []
    current = url
    pages = 0
    truncated = False
    while current:
        payload = _request_json(current)
        page_values = payload.get("value")
        if not isinstance(page_values, list) or any(not isinstance(row, dict) for row in page_values):
            raise HmrcUnavailable("HMRC returned an unexpected OData response shape.")
        values.extend(page_values)
        pages += 1
        next_link = payload.get("@odata.nextLink")
        if not next_link:
            current = ""
        else:
            if not isinstance(next_link, str):
                raise HmrcUnavailable("HMRC returned an invalid pagination link.")
            _validate_next_link(next_link)
            if pages >= MAX_PAGES:
                truncated = True
                current = ""
            else:
                time.sleep(1.05)
                current = next_link
    return values, truncated


def _partner_country(partner_code: int) -> dict:
    code = str(partner_code).zfill(3)
    url = _odata_url("Country", {
        "$filter": f"CountryCodeNumeric eq '{code}'",
        "$select": "CountryId,CountryCodeNumeric,CountryCodeAlpha,CountryName",
        "$top": "10",
    })
    rows, _ = _fetch_values(url)
    matches = [
        row for row in rows
        if str(row.get("CountryCodeNumeric") or "").zfill(3) == code
        and row.get("CountryId") is not None
    ]
    if len(matches) != 1:
        raise HmrcQueryError("HMRC has no unique country mapping for the selected partner code.")
    return matches[0]


def fetch_country_reference() -> dict:
    """Fetch HMRC's own country codes for provider-specific country selection."""
    url = _odata_url("Country", {
        "$select": "CountryId,CountryCodeNumeric,CountryCodeAlpha,CountryName",
        "$top": "1000",
    })
    rows, truncated = _fetch_values(url)
    items = []
    for row in rows:
        numeric = str(row.get("CountryCodeNumeric") or "").strip()
        name = str(row.get("CountryName") or "").strip()
        if not numeric.isdigit() or not name:
            continue
        alpha = str(row.get("CountryCodeAlpha") or "").strip().upper()
        items.append({
            "code": int(numeric),
            "source_country_code": str(row.get("CountryId")),
            "name": name,
            "iso2": alpha if len(alpha) == 2 else None,
            "iso3": alpha if len(alpha) == 3 else None,
            "provider": "hmrc_uk_trade_info",
            "is_reporter": int(numeric) == 826,
        })
    return {
        "items": sorted(items, key=lambda item: (item["name"].casefold(), item["code"])),
        "source_url": url,
        "truncated": truncated,
    }


def _commodities(hs_code: str) -> tuple[list[dict], str]:
    code = str(hs_code).strip()
    fields = {
        2: ("Hs2Code", "Hs2Description"),
        4: ("Hs4Code", "Hs4Description"),
        6: ("Hs6Code", "Hs6Description"),
    }
    if len(code) not in fields or not code.isdigit():
        raise HmrcQueryError("HMRC OTS supports HS2, HS4 or HS6 product codes; TOTAL is not supported.")
    code_field, description_field = fields[len(code)]
    url = _odata_url("Commodity", {
        "$filter": f"{code_field} eq '{code}'",
        "$select": f"CommodityId,{code_field},{description_field}",
        "$top": "1000",
    })
    rows, _ = _fetch_values(url)
    matches = [
        row for row in rows
        if str(row.get(code_field) or "") == code and row.get("CommodityId") is not None
    ]
    if not matches:
        raise HmrcQueryError("HMRC OTS has no commodity entry for the selected HS code.")
    description = next(
        (str(row.get(description_field)).strip() for row in matches if row.get(description_field)),
        "",
    )
    return matches, description


def _suppression_status(value) -> str:
    try:
        index = int(value)
    except (TypeError, ValueError):
        return "unknown"
    if index == 0:
        return "none"
    if index == 1:
        return "complete"
    if 2 <= index <= 5:
        return "partial"
    return "unknown"


def fetch_trade_records(*, reporter_code: int, partner_code: int, flow_code: str, hs_code: str, periods: list[str]) -> dict:
    """Fetch aggregate monthly UK OTS rows only; never query trader-level feeds."""
    if reporter_code != 826:
        raise HmrcQueryError("HMRC OTS only reports UK trade; the reporter must be the United Kingdom (826).")
    if flow_code not in {"M", "X"}:
        raise HmrcQueryError("HMRC OTS supports imports (M) and exports (X) only.")
    if not isinstance(periods, list) or not periods or len(periods) > 24:
        raise HmrcQueryError("HMRC OTS accepts between 1 and 24 monthly periods.")
    if any(not isinstance(period, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period) for period in periods):
        raise HmrcQueryError("HMRC OTS periods must use YYYY-MM monthly format.")

    if len(str(hs_code)) not in {2, 4, 6} or not str(hs_code).isdigit():
        raise HmrcQueryError("HMRC OTS supports HS2, HS4 or HS6 product codes; TOTAL is not supported.")
    country = _partner_country(partner_code)
    time.sleep(1.05)
    commodities, description = _commodities(hs_code)
    time.sleep(1.05)
    commodity_ids = sorted({int(row["CommodityId"]) for row in commodities})
    flow_ids = (1, 3) if flow_code == "M" else (2, 4)
    flow_filter = " or ".join(f"FlowTypeId eq {flow_id}" for flow_id in flow_ids)
    commodity_filter = " or ".join(f"CommodityId eq {commodity_id}" for commodity_id in commodity_ids)

    records = []
    request_urls_by_period = {}
    truncated = False
    for index, period in enumerate(periods):
        if index:
            time.sleep(1.05)
        year, month = map(int, period.split("-"))
        month_id = year * 100 + month
        params = {
            "$filter": (
                f"MonthId eq {month_id} and CountryId eq {int(country['CountryId'])} "
                f"and ({flow_filter}) and ({commodity_filter})"
            ),
            "$select": "MonthId,FlowTypeId,SuppressionIndex,CommodityId,CountryId,Value,NetMass,SuppUnit",
            "$top": str(PAGE_SIZE),
        }
        url = _odata_url("OTS", params)
        request_urls_by_period[period] = url
        rows, period_truncated = _fetch_values(url)
        truncated = truncated or period_truncated
        for row in rows:
            month_value = row.get("MonthId")
            if month_value is None:
                continue
            month_text = str(month_value)
            if not re.fullmatch(r"[0-9]{6}", month_text):
                continue
            flow_id = row.get("FlowTypeId")
            if flow_id not in flow_ids:
                continue
            records.append({
                "period": f"{month_text[:4]}-{month_text[4:]}",
                "reporterCode": 826,
                "reporterISO": "GBR",
                "partnerCode": int(country["CountryCodeNumeric"]) if str(country.get("CountryCodeNumeric", "")).isdigit() else None,
                "partnerISO": (
                    str(country.get("CountryCodeAlpha")).upper()
                    if isinstance(country.get("CountryCodeAlpha"), str)
                    and len(str(country.get("CountryCodeAlpha"))) == 3
                    else None
                ),
                "sourceReporterCode": "GB",
                "sourcePartnerCode": str(country["CountryId"]),
                "flowCode": flow_code,
                "cmdCode": hs_code,
                "cmdDesc": description or None,
                "primaryValue": row.get("Value"),
                "tradeValueCurrency": "GBP",
                "netWgt": row.get("NetMass"),
                "qty": None,
                "qtyUnitAbbr": None,
                "suppressionStatus": _suppression_status(row.get("SuppressionIndex")),
                "suppressionIndex": row.get("SuppressionIndex"),
                "valuationBasis": "HMRC OTS Value (GBP)",
                "commodityId": row.get("CommodityId"),
                "countryId": row.get("CountryId"),
                "flowTypeId": flow_id,
            })

    source_url = next(iter(request_urls_by_period.values()))
    return {
        "records": records,
        "metadata": {
            "provider": "HMRC UK Trade Info",
            "provider_mode": "OTS_monthly",
            "dataset": "OTS",
            "periods": periods,
            "record_count": len(records),
            "limit_per_query": PAGE_SIZE,
            "truncated": truncated,
            "request_urls_by_period": request_urls_by_period,
            "source_url": source_url,
            "currency": "GBP",
            "partner_country_semantics": (
                "UK imports: country of dispatch, which is not necessarily country of origin; "
                "UK exports: destination/partner country."
            ),
            "suppression_policy": "SuppressionIndex is preserved; suppressed values are never converted to zero.",
            "trader_level_data_used": False,
        },
    }
