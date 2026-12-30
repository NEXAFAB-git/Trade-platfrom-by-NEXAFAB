from __future__ import annotations

import json
import os
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://api.census.gov/data/timeseries/intltrade"
COUNTRY_REFERENCE_PERIOD = "2024-01"
REQUIRED_NOTICE = (
    "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau."
)


class CensusUnavailable(RuntimeError):
    pass


class CensusRateLimited(RuntimeError):
    pass


class CensusAuthenticationError(RuntimeError):
    pass


class CensusQueryError(ValueError):
    pass


def _api_key() -> str:
    key = (os.environ.get("US_CENSUS_API_KEY") or "").strip()
    if not key:
        raise CensusAuthenticationError("US Census API key is not configured on the server.")
    return key


def _request_json(url: str):
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "IMPEX-Trade-Intelligence/1.0",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(16_000_000).decode("utf-8")
            if not raw.strip():
                return []
            payload = json.loads(raw)
    except HTTPError as exc:
        if exc.code == 429:
            raise CensusRateLimited("U.S. Census API rate limit reached; retry later.") from exc
        if exc.code in (401, 403):
            raise CensusAuthenticationError("U.S. Census API rejected the configured API key.") from exc
        if exc.code in (400, 404, 422):
            raise CensusQueryError("U.S. Census API rejected the filtered trade query.") from exc
        raise CensusUnavailable("U.S. Census API returned a server error.") from exc
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CensusUnavailable("U.S. Census API is temporarily unavailable.") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise CensusQueryError(str(payload["error"])[:300])
    if payload == []:
        return []
    if not isinstance(payload, list) or not isinstance(payload[0], list):
        raise CensusUnavailable("U.S. Census API returned an unexpected table response.")
    return payload


def _decimal(value):
    if value in (None, "", "-", "null"):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise CensusUnavailable("U.S. Census API returned a non-numeric measure.") from exc


def _row_dicts(payload) -> list[dict]:
    if not isinstance(payload, list) or not payload:
        return []
    header = payload[0]
    if not isinstance(header, list) or any(not isinstance(key, str) for key in header):
        raise CensusUnavailable("U.S. Census API response headers are malformed.")
    rows = []
    for values in payload[1:]:
        if not isinstance(values, list) or len(values) != len(header):
            raise CensusUnavailable("U.S. Census API response row does not match its header.")
        rows.append(dict(zip(header, values)))
    return rows


def fetch_country_reference() -> dict:
    """Return the Census-native four-digit CTY_CODE reference list."""
    key = _api_key()
    params = {
        "get": "CTY_CODE,CTY_NAME,ALL_VAL_MO",
        "time": COUNTRY_REFERENCE_PERIOD,
        "key": key,
    }
    url = f"{BASE_URL}/exports/hs?{urlencode(params)}"
    safe_url = f"{BASE_URL}/exports/hs?{urlencode({key: value for key, value in params.items() if key != 'key'})}&key=[REDACTED]"
    rows = _row_dicts(_request_json(url))
    seen = {}
    for row in rows:
        code = str(row.get("CTY_CODE") or "").strip()
        name = str(row.get("CTY_NAME") or "").strip()
        if not re.fullmatch(r"[0-9]{4}", code) or not name or name.upper() == "TOTAL FOR ALL COUNTRIES":
            continue
        seen[code] = {
            "code": code,
            "source_country_code": code,
            "name": name,
            "iso2": None,
            "iso3": None,
            "is_reporter": False,
            "provider": "us_census_trade",
        }
    return {
        "items": sorted(seen.values(), key=lambda item: (item["name"].casefold(), item["source_country_code"])),
        "source_url": safe_url,
        "reference_period": COUNTRY_REFERENCE_PERIOD,
    }


def fetch_trade_records(*, reporter_code: int, partner_code: int, flow_code: str, hs_code: str, periods: list[str]) -> dict:
    """Fetch monthly U.S. aggregate HS trade statistics and historical duty benchmarks."""
    if reporter_code != 842:
        raise CensusQueryError("U.S. Census trade data only supports the United States as reporter (842).")
    partner_text = str(partner_code).strip()
    if isinstance(partner_code, bool) or not re.fullmatch(r"[0-9]{4}", partner_text):
        raise CensusQueryError("U.S. Census partner codes must be four-digit CTY_CODE values.")
    if flow_code not in {"M", "X"}:
        raise CensusQueryError("U.S. Census trade data supports imports (M) and exports (X) only.")
    code = str(hs_code)
    if not re.fullmatch(r"(?:[0-9]{2}|[0-9]{4}|[0-9]{6})", code):
        raise CensusQueryError("U.S. Census HS adapter supports HS2, HS4 or HS6 codes.")
    if not isinstance(periods, list) or not 1 <= len(periods) <= 24:
        raise CensusQueryError("U.S. Census adapter accepts between 1 and 24 monthly periods.")
    if any(not isinstance(period, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period) for period in periods):
        raise CensusQueryError("U.S. Census periods must use YYYY-MM monthly format.")

    key = _api_key()
    endpoint = "imports/hs" if flow_code == "M" else "exports/hs"
    commodity_variable = "I_COMMODITY" if flow_code == "M" else "E_COMMODITY"
    level = f"HS{len(code)}"
    if flow_code == "M":
        variables = (
            "CTY_CODE,CTY_NAME,I_COMMODITY,I_COMMODITY_LDESC,COMM_LVL,"
            "CON_VAL_MO,CON_CIF_MO,DUT_VAL_MO,CAL_DUT_MO,CON_CHA_MO,"
            "CON_QY1_MO,UNIT_QY1,LAST_UPDATE,SUMMARY_LVL,time"
        )
    else:
        variables = (
            "CTY_CODE,CTY_NAME,E_COMMODITY,E_COMMODITY_LDESC,COMM_LVL,"
            "ALL_VAL_MO,QTY_1_MO,UNIT_QY1,LAST_UPDATE,SUMMARY_LVL,time"
        )

    records = []
    request_urls_by_period = {}
    last_update = None
    for index, period in enumerate(periods):
        if index:
            time.sleep(1.05)
        params = {
            "get": variables,
            "COMM_LVL": level,
            "CTY_CODE": str(partner_code),
            commodity_variable: code,
            "time": period,
            "key": key,
        }
        url = f"{BASE_URL}/{endpoint}?{urlencode(params)}"
        safe_params = {name: value for name, value in params.items() if name != "key"}
        request_urls_by_period[period] = f"{BASE_URL}/{endpoint}?{urlencode(safe_params)}&key=[REDACTED]"
        rows = _row_dicts(_request_json(url))
        for row in rows:
            row_period = str(row.get("time") or period)
            if row_period != period:
                continue
            if str(row.get("CTY_CODE") or "") != str(partner_code):
                continue
            if str(row.get(commodity_variable) or "") != code:
                continue
            if str(row.get("COMM_LVL") or "") != level:
                continue

            if flow_code == "M":
                trade_value = _decimal(row.get("CON_VAL_MO"))
                dutiable_value = _decimal(row.get("DUT_VAL_MO"))
                calculated_duty = _decimal(row.get("CAL_DUT_MO"))
                cif_value = _decimal(row.get("CON_CIF_MO"))
                charges = _decimal(row.get("CON_CHA_MO"))
                quantity = _decimal(row.get("CON_QY1_MO"))
                valuation_basis = "U.S. imports for consumption total value (USD)"
                duty_basis = "CAL_DUT_MO divided by DUT_VAL_MO; historical aggregate effective duty ratio, not a statutory tariff rate."
                charges_basis = "CON_CHA_MO; imports-for-consumption charges, not a freight-only quote."
            else:
                trade_value = _decimal(row.get("ALL_VAL_MO"))
                dutiable_value = calculated_duty = cif_value = charges = None
                quantity = _decimal(row.get("QTY_1_MO"))
                valuation_basis = "U.S. total exports value (USD)"
                duty_basis = charges_basis = None

            effective_ratio = None
            if dutiable_value is not None and dutiable_value > 0 and calculated_duty is not None:
                effective_ratio = calculated_duty / dutiable_value

            last_update = row.get("LAST_UPDATE") or last_update
            summary_level = str(row.get("SUMMARY_LVL") or "")
            records.append({
                "period": period,
                "reporterCode": 842,
                "reporterISO": "USA",
                "partnerCode": None,
                "partnerISO": None,
                "sourceReporterCode": "US",
                "sourcePartnerCode": str(row.get("CTY_CODE")),
                "sourcePartnerName": row.get("CTY_NAME"),
                "flowCode": flow_code,
                "cmdCode": code,
                "cmdDesc": row.get("I_COMMODITY_LDESC") if flow_code == "M" else row.get("E_COMMODITY_LDESC"),
                "classificationSystem": "HS",
                "primaryValue": str(trade_value) if trade_value is not None else None,
                "tradeValueCurrency": "USD",
                "netWgt": None,
                "qty": str(quantity) if quantity is not None else None,
                "qtyUnitAbbr": row.get("UNIT_QY1"),
                "calculatedDuty": str(calculated_duty) if calculated_duty is not None else None,
                "dutiableValue": str(dutiable_value) if dutiable_value is not None else None,
                "cifValue": str(cif_value) if cif_value is not None else None,
                "chargesAmount": str(charges) if charges is not None else None,
                "effectiveDutyRatio": str(effective_ratio) if effective_ratio is not None else None,
                "dutyCurrency": "USD" if calculated_duty is not None else None,
                "cifCurrency": "USD" if cif_value is not None else None,
                "chargesCurrency": "USD" if charges is not None else None,
                "dutyMeasureBasis": duty_basis,
                "chargesMeasureBasis": charges_basis,
                "suppressionStatus": "partial" if summary_level == "CGP" else "unknown",
                "estimationFlag": False,
                "valuationBasis": valuation_basis,
                "summaryLevel": summary_level or None,
            })

    source_url = next(iter(request_urls_by_period.values()))
    return {
        "records": records,
        "metadata": {
            "provider": "U.S. Census International Trade API",
            "provider_mode": f"{endpoint}_monthly",
            "dataset": f"timeseries/intltrade/{endpoint}",
            "source_revision": last_update,
            "periods": periods,
            "record_count": len(records),
            "truncated": False,
            "request_urls_by_period": request_urls_by_period,
            "source_url": source_url,
            "currency": "USD",
            "reporter_scope": "United States only (reporter code 842).",
            "partner_code_system": "U.S. Census four-digit CTY_CODE; do not treat as ISO or UN Comtrade numeric code.",
            "partner_country_semantics": "Census CTY_CODE partner classification as defined by the selected dataset; preserve the source country label and do not automatically relabel as country of origin.",
            "duty_metric_semantics": (
                "For imports only, CAL_DUT_MO and DUT_VAL_MO support a historical aggregate effective duty ratio. "
                "This is not a statutory tariff rate and must not replace an official tariff schedule."
            ),
            "cif_metric_semantics": "CON_CIF_MO is aggregate imports-for-consumption CIF value, not a shipment-specific cost.",
            "charges_metric_semantics": "CON_CHA_MO is aggregate imports-for-consumption charges, not a freight-only quote.",
            "required_notice": REQUIRED_NOTICE,
            "trader_level_data_used": False,
        },
    }
