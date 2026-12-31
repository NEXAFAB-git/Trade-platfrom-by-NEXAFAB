"""Central, fail-closed provider capability and configuration registry.

This registry describes provider coverage and activation prerequisites. It never
stores credentials, and a free API key alone never satisfies a commercial-use
permission requirement.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class ProviderSpec:
    code: str
    name: str
    domain: str
    priority: int
    readiness: str
    data_use_status: str
    coverage: str
    granularity: str
    capabilities: tuple[str, ...]
    enable_env: str | None = None
    credential_env: tuple[str, ...] = ()
    evidence_env: str | None = None
    default_enabled: bool = False
    notes: str = ""


PROVIDERS = (
    ProviderSpec(
        code="hmrc_uk_trade_info", name="HMRC UK Trade Info",
        domain="trade_statistics", priority=10, readiness="implemented",
        data_use_status="dataset_review_required",
        coverage="UK-reported aggregate trade with partner countries",
        granularity="monthly",
        capabilities=("hs_code", "trade_direction", "reporter_country", "partner_country", "date_range", "monthly", "suppression_metadata", "net_weight"),
        enable_env="IMPEX_PROVIDER_HMRC_ENABLED",
        evidence_env="IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE",
        notes="Use aggregate OTS/RTS only; exclude trader-level records and preserve suppression and partner-country semantics.",
    ),
    ProviderSpec(
        code="eurostat_comext", name="Eurostat Comext",
        domain="trade_statistics", priority=20, readiness="implemented",
        data_use_status="conditional_dataset_review_required",
        coverage="EU declaring-country trade; partner and product coverage varies",
        granularity="monthly",
        capabilities=("hs_code", "trade_direction", "reporter_country", "partner_country", "date_range", "monthly", "net_weight"),
        enable_env="IMPEX_PROVIDER_EUROSTAT_ENABLED",
        evidence_env="IMPEX_PROVIDER_EUROSTAT_DATA_USE_EVIDENCE",
        notes="Commercial reuse must exclude third-party and country/classification combinations excluded by Eurostat's reuse policy.",
    ),
    ProviderSpec(
        code="us_census_trade", name="U.S. Census International Trade API",
        domain="trade_statistics", priority=30, readiness="implemented",
        data_use_status="terms_review_required",
        coverage="U.S.-reported aggregate imports and exports",
        granularity="monthly",
        capabilities=("hs_code", "trade_direction", "reporter_country", "partner_country", "date_range", "monthly", "historical_duty_benchmark", "cif_value", "charges", "quantity"),
        enable_env="IMPEX_PROVIDER_US_CENSUS_ENABLED",
        credential_env=("US_CENSUS_API_KEY",),
        evidence_env="IMPEX_PROVIDER_US_CENSUS_DATA_USE_EVIDENCE",
        notes="Keep API key server-side, preserve required non-endorsement notice, and never infer trader identities.",
    ),
    ProviderSpec(
        code="wto_ttd", name="WTO Tariff & Trade Data",
        domain="trade_statistics", priority=40, readiness="planned",
        data_use_status="written_commercial_approval_required",
        coverage="More than 150 economies; reporter/product/period detail varies by dataset",
        granularity="annual, quarterly or monthly depending on series",
        capabilities=("hs_code", "trade_direction", "reporter_country", "partner_country", "date_range", "tariff"),
        enable_env="IMPEX_PROVIDER_WTO_ENABLED",
        credential_env=("WTO_TTD_API_KEY",),
        evidence_env="IMPEX_PROVIDER_WTO_COMMERCIAL_APPROVAL_REFERENCE",
        notes="Free registration/API access does not grant commercial-use or redistribution rights. API Standard and PLUS have different dataset access.",
    ),
    ProviderSpec(
        code="un_comtrade", name="UN Comtrade",
        domain="trade_statistics", priority=50, readiness="implemented",
        data_use_status="written_redistribution_permission_required",
        coverage="Approximately 200 reporting economies/areas; actual reporter/partner/product coverage varies",
        granularity="annual in the current IMPEX adapter",
        capabilities=("hs_code", "trade_direction", "reporter_country", "partner_country", "date_range"),
        enable_env="IMPEX_PROVIDER_UN_COMTRADE_ENABLED",
        # API key is optional: without it the adapter uses the restricted public-preview endpoint.
        evidence_env="IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE",
        notes="Disabled by default. Activate only after UNSD's written permission covers IMPEX's commercial display, storage and redistribution use.",
    ),
    ProviderSpec(
        code="pakistan_fbr_tariff", name="Pakistan FBR customs tariff",
        domain="tariffs", priority=10, readiness="manual_import",
        data_use_status="operator_source_review_required",
        coverage="Pakistan import tariff schedules; publication/version specific",
        granularity="effective-dated tariff lines",
        capabilities=("hs_code", "origin_country", "effective_date", "duty_components"),
        notes="Use the official schedule and operator-reviewed source evidence; not a live customs ruling.",
    ),
    ProviderSpec(
        code="swiss_tares", name="Swiss Federal Customs Tares",
        domain="tariffs", priority=20, readiness="manual_import",
        data_use_status="operator_source_review_required",
        coverage="Switzerland tariff nomenclature and duty information",
        granularity="effective-dated tariff lines",
        capabilities=("hs_code", "origin_country", "effective_date", "duty_components"),
        notes="Import only source files whose current reuse conditions have been reviewed.",
    ),
    ProviderSpec(
        code="frankfurter", name="Frankfurter FX",
        domain="foreign_exchange", priority=10, readiness="planned",
        data_use_status="public_reference_data",
        coverage="Currencies supported by the upstream reference-rate source",
        granularity="daily reference rates",
        capabilities=("currency_pair", "effective_date"),
        default_enabled=False,
        notes="Catalogued for a future FX integration; no FX adapter is included in this mainline milestone.",
    ),
    ProviderSpec(
        code="vizion", name="Vizion",
        domain="shipment_tracking", priority=10, readiness="planned",
        data_use_status="commercial_account_required",
        coverage="Provider-supported container/carrier coverage; verify by carrier and route",
        granularity="operational shipment milestones",
        capabilities=("container_id", "shipment_status", "vessel", "eta", "event_date"),
        enable_env="IMPEX_PROVIDER_VIZION_ENABLED",
        credential_env=("VIZION_API_KEY", "IMPEX_PUBLIC_BASE_URL"),
        notes="Optional commercial integration; disabled unless explicitly enabled and credentials are configured.",
    ),
    ProviderSpec(
        code="aishub", name="AISHub",
        domain="vessel_ais", priority=10, readiness="planned",
        data_use_status="qualifying_receiver_and_derived_use_review_required",
        coverage="Community receiver footprint; no guaranteed global coverage",
        granularity="AIS position reports",
        capabilities=("vessel_imo", "vessel_position", "position_time"),
        enable_env="IMPEX_PROVIDER_AISHUB_ENABLED",
        evidence_env="IMPEX_PROVIDER_AISHUB_CONTRIBUTION_REFERENCE",
        notes="Contribution-gated and not a substitute for container-level or shipment milestone tracking.",
    ),
)


class ProviderConfigurationError(RuntimeError):
    pass


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def provider_status(spec: ProviderSpec, environ: Mapping[str, str] | None = None) -> dict:
    env = os.environ if environ is None else environ
    missing_credentials = [key for key in spec.credential_env if not (env.get(key) or "").strip()]
    evidence = (env.get(spec.evidence_env) or "").strip() if spec.evidence_env else ""
    enabled = spec.default_enabled or (bool(spec.enable_env) and _truthy(env.get(spec.enable_env)))

    if spec.readiness == "planned":
        state = "adapter_not_implemented"
    elif spec.readiness == "manual_import":
        state = "manual_import_only"
    elif spec.evidence_env and not evidence:
        state = "permission_or_source_review_required"
    elif missing_credentials:
        state = "credentials_missing"
    elif spec.enable_env and not enabled:
        state = "disabled"
    elif not enabled:
        state = "disabled"
    else:
        state = "active"

    # A permission evidence reference is an operator assertion, not an automated
    # legal determination. The deployment owner must retain the actual approval.
    if state == "active" and spec.data_use_status in {
        "written_commercial_approval_required",
        "written_redistribution_permission_required",
        "operator_source_review_required",
        "conditional_dataset_review_required",
        "dataset_review_required",
        "terms_review_required",
        "qualifying_receiver_and_derived_use_review_required",
    }:
        state = "active_after_recorded_review"

    return {
        "code": spec.code,
        "name": spec.name,
        "domain": spec.domain,
        "priority": spec.priority,
        "state": state,
        "eligible": state in {"active", "active_after_recorded_review"},
        "readiness": spec.readiness,
        "data_use_status": spec.data_use_status,
        "coverage": spec.coverage,
        "granularity": spec.granularity,
        "capabilities": list(spec.capabilities),
        "credentials_configured": not missing_credentials,
        "missing_credentials": missing_credentials,
        "permission_or_review_reference_configured": bool(evidence),
        "notes": spec.notes,
    }


def list_provider_statuses(domain: str | None = None, environ: Mapping[str, str] | None = None) -> list[dict]:
    specs = (item for item in PROVIDERS if domain is None or item.domain == domain)
    return [provider_status(item, environ) for item in sorted(specs, key=lambda item: (item.domain, item.priority, item.code))]


def get_provider_spec(code: str) -> ProviderSpec | None:
    return next((item for item in PROVIDERS if item.code == code), None)


def is_provider_active(code: str, environ: Mapping[str, str] | None = None) -> bool:
    spec = get_provider_spec(code)
    return bool(spec and provider_status(spec, environ)["eligible"])


def select_trade_statistics_providers(
    requested_code: str | None = None,
    environ: Mapping[str, str] | None = None,
    filters: Mapping[str, object] | None = None,
) -> list[dict]:
    """Return every implemented, enabled provider compatible with the query."""
    candidates = [item for item in PROVIDERS if item.domain == "trade_statistics"]
    if requested_code:
        candidates = [item for item in candidates if item.code == requested_code]
    selected = []
    for spec in sorted(candidates, key=lambda item: (item.priority, item.code)):
        status = provider_status(spec, environ)
        if not status["eligible"] or spec.readiness != "implemented":
            continue
        if spec.code == "hmrc_uk_trade_info":
            if (
                not filters
                or filters.get("reporter_code") != 826
                or not isinstance(filters.get("partner_code"), int)
                or not 0 <= filters.get("partner_code") <= 999
                or filters.get("period_frequency") != "monthly"
            ):
                continue
        elif spec.code == "eurostat_comext":
            partner = filters.get("partner_code") if filters else None
            if (
                not filters
                or filters.get("period_frequency") != "monthly"
                or filters.get("reporter_code") not in {
                    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES",
                    "FI", "FR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT",
                    "NL", "PL", "PT", "RO", "SE", "SI", "SK",
                }
                or not isinstance(partner, str)
                or len(partner) != 2
                or not partner.isalpha()
            ):
                continue
        elif spec.code == "us_census_trade":
            partner = filters.get("partner_code") if filters else None
            if (
                not filters
                or filters.get("reporter_code") != 842
                or not isinstance(partner, str)
                or len(partner) != 4
                or not partner.isdigit()
                or filters.get("period_frequency") != "monthly"
            ):
                continue
        elif spec.code == "un_comtrade":
            if (
                not filters
                or filters.get("period_frequency") != "annual"
                or not isinstance(filters.get("reporter_code"), int)
                or not isinstance(filters.get("partner_code"), int)
                or not 0 <= filters.get("reporter_code") <= 999
                or not 0 <= filters.get("partner_code") <= 999
            ):
                continue
        selected.append(status)
    return selected


def select_trade_statistics_provider(
    requested_code: str | None = None,
    environ: Mapping[str, str] | None = None,
    filters: Mapping[str, object] | None = None,
) -> dict | None:
    """Select the highest-priority compatible provider; explicit selection never falls back."""
    candidates = select_trade_statistics_providers(requested_code, environ, filters)
    return candidates[0] if candidates else None
