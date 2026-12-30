from __future__ import annotations

import json
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409"
DATASET = "DS-045409"
EU_REPORTERS = {
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES",
    "FI", "FR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT",
    "NL", "PL", "PT", "RO", "SE", "SI", "SK",
}


class EurostatUnavailable(RuntimeError):
    pass


class EurostatQueryError(ValueError):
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
        with urlopen(request, timeout=25) as response:
            payload = json.loads(response.read(24_000_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code in (400, 404, 422):
            raise EurostatQueryError("Eurostat Comext rejected the filtered dataset query.") from exc
        raise EurostatUnavailable("Eurostat Comext returned an HTTP error.") from exc
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EurostatUnavailable("Eurostat Comext is temporarily unavailable.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("id"), list):
        raise EurostatUnavailable("Eurostat Comext returned an unexpected JSON-stat response.")
    return payload


def _dimension_codes(dimension: dict) -> list[str]:
    category = dimension.get("category", {})
    index = category.get("index")
    if isinstance(index, dict):
        return [
            code for code, _ in sorted(index.items(), key=lambda item: item[1])
        ]
    if isinstance(index, list):
        return [str(code) for code in index]
    label = category.get("label")
    if isinstance(label, dict):
        return list(label.keys())
    raise EurostatUnavailable("Eurostat JSON-stat dimension has no category index.")


def parse_jsonstat_observations(payload: dict) -> list[dict]:
    """Flatten the filtered Comext JSON-stat cube into normalized observations."""
    ids = payload.get("id")
    sizes = payload.get("size")
    dimensions = payload.get("dimension")
    if (
        not isinstance(ids, list)
        or not isinstance(sizes, list)
        or len(ids) != len(sizes)
        or not isinstance(dimensions, dict)
    ):
        raise EurostatUnavailable("Eurostat JSON-stat dimension metadata is incomplete.")

    normalized_ids = [str(item).lower() for item in ids]
    required = {"reporter", "partner", "product", "flow", "indicators", "time"}
    if not required.issubset(set(normalized_ids)):
        raise EurostatUnavailable("Eurostat Comext response is missing required trade dimensions.")

    category_codes = {}
    category_labels = {}
    for dimension_id in ids:
        key = str(dimension_id).lower()
        dimension = dimensions.get(dimension_id) or dimensions.get(key)
        if not isinstance(dimension, dict):
            raise EurostatUnavailable(f"Eurostat dimension metadata is missing: {dimension_id}.")
        category_codes[key] = _dimension_codes(dimension)
        labels = dimension.get("category", {}).get("label", {})
        category_labels[key] = labels if isinstance(labels, dict) else {}

    raw_values = payload.get("value")
    if isinstance(raw_values, dict):
        value_map = {int(key): value for key, value in raw_values.items()}
    elif isinstance(raw_values, list):
        value_map = {index: value for index, value in enumerate(raw_values) if value is not None}
    else:
        value_map = {}
    raw_status = payload.get("status") or {}
    if isinstance(raw_status, dict):
        status_map = {int(key): value for key, value in raw_status.items()}
    elif isinstance(raw_status, list):
        status_map = {index: value for index, value in enumerate(raw_status) if value}
    else:
        status_map = {}

    grouped: dict[tuple, dict] = {}
    for flat_index in sorted(set(value_map) | set(status_map)):
        remainder = flat_index
        coordinates = [0] * len(sizes)
        for position in range(len(sizes) - 1, -1, -1):
            size = int(sizes[position])
            if size <= 0:
                raise EurostatUnavailable("Eurostat JSON-stat response has an invalid dimension size.")
            coordinates[position] = remainder % size
            remainder //= size
        if remainder:
            raise EurostatUnavailable("Eurostat JSON-stat value index is outside the declared cube.")

        codes = {
            normalized_ids[index]: category_codes[normalized_ids[index]][coordinate]
            for index, coordinate in enumerate(coordinates)
        }
        reporter = str(codes["reporter"]).upper()
        partner = str(codes["partner"]).upper()
        product = str(codes["product"])
        flow = str(codes["flow"])
        indicator = str(codes["indicators"]).upper()
        period = str(codes["time"])
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period):
            continue
        if indicator not in {"VALUE_IN_EUROS", "QUANTITY_IN_100KG"}:
            continue

        key = (period, reporter, partner, product, flow)
        row = grouped.setdefault(key, {
            "period": period,
            "reporterCode": None,
            "partnerCode": None,
            "reporterISO": None,
            "partnerISO": None,
            "sourceReporterCode": reporter,
            "sourcePartnerCode": partner,
            "flowCode": "M" if flow == "1" else "X" if flow == "2" else None,
            "cmdCode": product,
            "cmdDesc": category_labels.get("product", {}).get(product),
            "classificationSystem": "HS",
            "primaryValue": None,
            "tradeValueCurrency": "EUR",
            "netWgt": None,
            "qty": None,
            "qtyUnitAbbr": None,
            "suppressionStatus": "none",
            "estimationFlag": False,
            "eurostatStatus": [],
            "valuationBasis": "Eurostat Comext trade value (EUR)",
        })
        value = value_map.get(flat_index)
        if value is not None:
            try:
                decimal_value = Decimal(str(value))
            except InvalidOperation as exc:
                raise EurostatUnavailable("Eurostat returned a non-numeric trade observation.") from exc
            if indicator == "VALUE_IN_EUROS":
                row["primaryValue"] = str(decimal_value)
            else:
                # Comext quantity indicator is expressed in 100 kg units.
                row["netWgt"] = str(decimal_value * Decimal("100"))

        status = status_map.get(flat_index)
        if status:
            status_text = str(status)
            row["eurostatStatus"].append({"indicator": indicator, "status": status_text})
            lowered = status_text.lower()
            if "e" in lowered:
                row["estimationFlag"] = True
            if "c" in lowered or "s" in lowered:
                row["suppressionStatus"] = "partial"
            elif row["suppressionStatus"] == "none":
                row["suppressionStatus"] = "unknown"

    output = []
    for row in grouped.values():
        row["eurostatStatus"] = json.dumps(row["eurostatStatus"], separators=(",", ":"))
        if row["flowCode"] and (row["primaryValue"] is not None or row["netWgt"] is not None or row["suppressionStatus"] != "none"):
            output.append(row)
    return output


def fetch_trade_records(*, reporter_code: str, partner_code: str, flow_code: str, hs_code: str, periods: list[str]) -> dict:
    """Fetch filtered monthly Comext observations for an EU reporting economy."""
    reporter = str(reporter_code).strip().upper()
    partner = str(partner_code).strip().upper()
    if reporter not in EU_REPORTERS:
        raise EurostatQueryError("Eurostat Comext commercial adapter is limited to EU-27 reporting economies.")
    if not re.fullmatch(r"[A-Z]{2}", partner):
        raise EurostatQueryError("Eurostat Comext partner must be an ISO alpha-2 country code.")
    if flow_code not in {"M", "X"}:
        raise EurostatQueryError("Eurostat Comext supports imports (M) and exports (X) only.")
    if not re.fullmatch(r"(?:[0-9]{2}|[0-9]{4}|[0-9]{6})", str(hs_code)):
        raise EurostatQueryError("Eurostat Comext supports HS2, HS4 or HS6 product codes in this adapter.")
    if not isinstance(periods, list) or not 1 <= len(periods) <= 24:
        raise EurostatQueryError("Eurostat Comext accepts between 1 and 24 monthly periods.")
    if any(not isinstance(period, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period) for period in periods):
        raise EurostatQueryError("Eurostat Comext periods must use YYYY-MM monthly format.")

    records = []
    request_urls_by_period = {}
    updated = None
    for index, period in enumerate(periods):
        if index:
            time.sleep(1.05)
        params = {
            "format": "JSON",
            "lang": "en",
            "freq": "M",
            "reporter": reporter,
            "partner": partner,
            "product": str(hs_code),
            "flow": "1" if flow_code == "M" else "2",
            "indicators": "VALUE_IN_EUROS,QUANTITY_IN_100KG",
            "time": period,
        }
        url = f"{BASE_URL}?{urlencode(params)}"
        request_urls_by_period[period] = url
        payload = _request_json(url)
        updated = payload.get("updated") or updated
        records.extend(parse_jsonstat_observations(payload))

    source_url = next(iter(request_urls_by_period.values()))
    return {
        "records": records,
        "metadata": {
            "provider": "Eurostat Comext",
            "provider_mode": "DS-045409_monthly",
            "dataset": DATASET,
            "source_revision": updated,
            "periods": periods,
            "record_count": len(records),
            "truncated": False,
            "request_urls_by_period": request_urls_by_period,
            "source_url": source_url,
            "currency": "EUR",
            "partner_country_semantics": (
                "Eurostat Comext partner dimension; preserve source definition and do not automatically relabel as country of origin."
            ),
            "suppression_policy": "JSON-stat status flags are retained; missing values are never converted to zero.",
            "reporter_scope": "EU-27 reporting economies only for the commercial adapter.",
        },
    }
