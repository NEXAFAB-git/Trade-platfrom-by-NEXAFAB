# IMPEX Multi-Provider Configuration

## Purpose

IMPEX owns the source-selection, normalization, provenance and calculation layers. Provider adapters are replaceable integrations; domain services must not depend on one vendor's API shape.

The central capability registry is implemented in `identity/provider_registry.py`. It describes provider domain, supported filters, geographic coverage, granularity, adapter readiness, data-use prerequisites, credential configuration and runtime state. It never returns secret values.

Authenticated business members with `procurement.read` can inspect the current capability catalog:

`GET /api/businesses/{business_id}/trade-intelligence/sources`

The search endpoint supports automatic, explicit and all-eligible selection modes. Automatic selection chooses the highest-priority compatible provider that is implemented, explicitly enabled and eligible under its recorded source-use requirements. Explicit selection never silently falls back. All-eligible selection queries every compatible enabled provider and preserves separate source identity/provenance for each result.

## Provider lifecycle and fail-closed rules

A provider is not eligible merely because its API is free or an API key is configured.

1. `adapter_not_implemented`: no production adapter; it cannot be selected.
2. `manual_import_only`: source data may only enter through a separately reviewed, controlled import process.
3. `permission_or_source_review_required`: required written permission or operator review reference is absent.
4. `credentials_missing`: required server-side credentials are absent.
5. `disabled`: operator has not explicitly enabled the provider.
6. `active_after_recorded_review`: the operator has supplied the required review/permission reference and explicitly enabled the provider.
7. `active`: implemented provider enabled without a special source-use review gate.

The review reference is an operator-controlled pointer to evidence; it is not a legal opinion or an automated verification. Retain the underlying permission, licence and review record outside source control. Do not set an approval reference until the exact commercial display, storage, caching, derived-use and redistribution rights have been confirmed.

## Initial capability matrix

| Provider | Domain | Coverage and granularity | Current state |
|---|---|---|---|
| HMRC UK Trade Info | Trade statistics | UK-reported aggregate OTS; monthly | Adapter implemented; disabled until OTS dataset/OGL review is recorded |
| Eurostat Comext | Trade statistics | EU-27 reporting economies; monthly | Adapter implemented; disabled until dataset/reporter commercial-reuse review is recorded |
| U.S. Census | Trade statistics | U.S.-reported aggregate trade; monthly; source-native CTY_CODE | Adapter implemented; disabled until API key and terms review are configured |
| WTO Tariff & Trade Data | Trade statistics / tariffs | 150+ economies; dataset dimensions vary | Adapter planned; written commercial-use and redistribution approval required |
| UN Comtrade | Trade statistics | Approx. 200 reporting economies/areas; current IMPEX adapter is annual | Implemented but blocked by default pending written UNSD redistribution permission |
| Pakistan FBR | Tariffs | Pakistan tariff-line schedules | Controlled/manual import; operator source review required |
| Swiss Tares | Tariffs | Swiss tariff-line schedules | Controlled/manual import; operator source review required |
| Frankfurter | FX | Supported currency pairs; daily reference rates | Separate FX v2 adapter implemented; each rate is timestamped and snapshotted; not a trade-statistics provider |
| Vizion | Shipment tracking | Provider/carrier-specific container milestones | Separate container-reference adapter and authenticated webhook intake implemented; requires API key and callback configuration |
| AISHub | Vessel AIS | Community receiver footprint; AIS position reports | Adapter planned; qualifying receiver and derived-use review required |

The trade-statistics registry is intentionally separate from the FX and shipment adapters. No provider is claimed to provide global, complete container tracking for free. Aggregate trade statistics must never be used as a substitute for operational shipment events.

## Environment configuration

Secrets must remain in the deployment secret manager and must never be committed to Git.

### U.S. Census International Trade API

```dotenv
US_CENSUS_API_KEY=
IMPEX_PROVIDER_US_CENSUS_ENABLED=false
IMPEX_PROVIDER_US_CENSUS_DATA_USE_EVIDENCE=
```

The adapter requires a server-side Census API key and a recorded terms review. It uses the U.S. as reporter (842) and four-digit Census `CTY_CODE` values for partners; retrieve those codes with `GET .../trade-intelligence/reference-countries?provider=us_census_trade`. The API's required non-endorsement notice is returned in result metadata and must be displayed. The adapter queries aggregate trade only and must not be used to identify individual traders or businesses.

For imports, the adapter preserves imports-for-consumption value, CIF value, dutiable value, calculated duty and charges. `CAL_DUT_MO / DUT_VAL_MO` is a historical aggregate effective-duty ratio, not a statutory tariff rate. CIF and charges are aggregate benchmarks, not shipment-specific freight quotes.

### Eurostat Comext

```dotenv
IMPEX_PROVIDER_EUROSTAT_ENABLED=false
IMPEX_PROVIDER_EUROSTAT_DATA_USE_EVIDENCE=
```

The adapter queries the filtered monthly DS-045409 dataset for EU-27 reporters only. Reporter and partner inputs must be ISO alpha-2 codes. Trade values are stored in EUR; Comext quantity values in 100 kg are converted to kg. Commercial reuse restrictions are dataset- and reporter-dependent, so the operator must review the exact series before enabling it. A free public API does not remove those restrictions.

### HMRC UK Trade Info

```dotenv
IMPEX_PROVIDER_HMRC_ENABLED=false
IMPEX_PROVIDER_HMRC_DATA_USE_EVIDENCE=
```

The OTS adapter only queries aggregate OTS rows, never trader-level feeds. It is scoped to UK reporter code 826 and monthly periods. The operator must verify the exact OTS dataset is covered by the Open Government Licence and record the review reference before enabling it. HMRC imports use the source's country-of-dispatch semantics; this is not necessarily country of origin. OTS values are GBP and suppression metadata is preserved.

### UN Comtrade

```dotenv
UN_COMTRADE_API_KEY=
IMPEX_PROVIDER_UN_COMTRADE_ENABLED=false
IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE=
```

The adapter refuses requests unless both the explicit enable flag and a permission reference are present. The permission reference must identify written UNSD approval that covers IMPEX's intended commercial use. The API key is optional: without it the adapter uses the restricted public-preview endpoint; with it, it uses the registered API. Neither public preview access nor a subscription key grants redistribution rights.

### Future shipment tracking integration

```dotenv
VIZION_API_KEY=
IMPEX_PUBLIC_BASE_URL=
IMPEX_PROVIDER_VIZION_ENABLED=false
```

The optional Vizion container-reference adapter and authenticated webhook intake are implemented. Keep the provider disabled until a commercial account, API key and public callback URL are configured. Manual shipment events remain available independently.

WTO remains unavailable until its adapter, response-schema tests, country/product coverage rules and written commercial-use approval are complete. Environment flags cannot make an unimplemented adapter eligible.

## Routing contract

The routing contract supports three selection modes:

- **Automatic:** choose the highest-priority compatible implemented and eligible provider.
- **Explicit:** use only the requested provider; if unavailable, incompatible or unapproved, return an explicit unavailable response.
- **All eligible:** query every implemented, enabled and compatible provider. Preserve separate provider identity, source URL, source-native codes and provider-specific semantics; do not deduplicate or merge observations across providers.

The current implementation includes four trade-statistics adapters: HMRC UK Trade Info, Eurostat Comext, U.S. Census and UN Comtrade. All remain disabled by default until their source-use prerequisites are recorded and each provider is explicitly enabled. All-eligible mode returns partial results with per-provider failures when at least one selected provider succeeds. Unsupported operational filters such as container ID, vessel name/IMO and shipment status are reported as not applied by aggregate statistics providers.

## Data correctness requirements for future adapters

- Preserve reporter, partner, trade flow, product classification and classification version, period, unit, currency, valuation basis, estimation/suppression flags, source record ID, source URL, retrieval timestamp and source revision where available.
- Never treat missing or suppressed data as zero.
- Never merge mirror observations from different reporters as duplicates.
- Preserve the source's exact meaning of origin, dispatch, consignment and partner country. Do not rename fields to fit the IMPEX filter labels if their semantics differ.
- Return per-filter coverage and unsupported-filter warnings. A filter must not be claimed as applied when a provider does not support it.
- Mark capped, stale, estimated or partial results explicitly.
- Do not derive named traders or company-level exports from aggregate statistics.

## Relationship to other IMPEX domains

- **Trade Intelligence:** selects statistical sources and stores source-provenanced observations.
- **Landed Cost:** consumes effective-dated tariff schedules, FX references and freight/insurance inputs. Customs rates and tax formulas remain jurisdiction-specific; unsupported duty components keep an estimate partial.
- **Shipment Management:** consumes carrier/container events and optional vessel AIS. It does not infer a container position from a vessel position.
- **Freight quotations:** require quote-specific carrier/forwarder integrations; a generic trade-statistics source is not a freight quote provider.

No production database, provider account or customs system is changed by this configuration layer.
