# IMPEX Trade Intelligence — Trade Statistics

## Current implementation boundary
Trade Intelligence now has four source adapters: HMRC UK Trade Info aggregate OTS for UK-reported monthly trade, Eurostat Comext DS-045409 for EU-27 reporter monthly trade, U.S. Census for U.S.-reported monthly trade, and UN Comtrade for annual trade. All are disabled for customer-facing use until their respective data-use prerequisites are recorded and providers are explicitly enabled. The normalized storage contract accepts annual `YYYY` and monthly `YYYY-MM` periods, retains provider-native country codes, classification/revision metadata, suppression status, currency and valuation basis. WTO remains a catalogued candidate; its adapter is not yet implemented. U.S. Census remains disabled until an API key and terms review are configured; its response includes historical duty/CIF/charges benchmarks. This is not a shipment-tracking feed and does not identify individual containers, vessels, bills of lading or shipment status.

## Provider selection and data access
- Provider capability and activation state are centralized in `identity/provider_registry.py`.
- `GET /api/businesses/{business_id}/trade-intelligence/sources` returns business-scoped provider capabilities, coverage, granularity, activation status and supported selection modes without exposing credentials.
- `POST /api/businesses/{business_id}/trade-intelligence/searches` accepts `selection_mode` values `automatic`, `explicit` or `all_eligible`. For explicit mode, include `provider`; do not include a provider for automatic or all-eligible mode.
- Search requests support `selection_mode=automatic`, `selection_mode=explicit` with a `provider` code, or `selection_mode=all_eligible`. If `provider` is supplied without a mode, the API treats it as explicit for backward compatibility. Explicit selection never silently falls back; all-eligible mode queries every compatible active provider.
- Annual and monthly periods cannot be mixed in one search. Automatic selection chooses HMRC for UK reporter code 826 with numeric partner codes up to 999 and monthly periods; Eurostat for EU-27 reporter ISO alpha-2 codes with ISO alpha-2 partners and monthly periods; U.S. Census for U.S. reporter code 842 paired with a four-digit Census CTY_CODE partner and monthly periods; UN Comtrade for numeric country codes up to 999 and annual periods. All-eligible mode returns every provider matching these capability and licence gates. Current provider scopes are complementary, so most queries match one source.
- HMRC queries use aggregate OTS rows only, are limited to UK reporter code 826, and map partner countries using HMRC's `CountryCodeNumeric`. Import partner semantics are country of dispatch, not necessarily origin; export partner semantics are destination. Values are GBP and suppression index is preserved.
- HMRC requires `IMPEX_PROVIDER_HMRC_ENABLED=true` plus an operator review reference after confirming OTS dataset reuse under the Open Government Licence.
- Eurostat Comext accepts ISO alpha-2 reporter/partner codes and monthly periods for EU-27 reporters only. It stores trade value in EUR and converts the source `QUANTITY_IN_100KG` indicator to kilograms. It preserves JSON-stat status flags and source revision metadata.
- Eurostat requires `IMPEX_PROVIDER_EUROSTAT_ENABLED=true` plus an operator review reference for the selected DS-045409 reporter series. The adapter's EU-27 reporter restriction reduces, but does not replace, the required dataset-specific commercial-use review.
- U.S. Census uses source-native four-digit `CTY_CODE` partner values, not ISO or UN Comtrade country codes. Retrieve the source-specific list with `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?provider=us_census_trade`. Preserve the Census partner-country label as source-defined; do not automatically relabel it as country of origin.
- U.S. Census imports expose `CAL_DUT_MO`, `DUT_VAL_MO`, `CON_CIF_MO` and `CON_CHA_MO`. The calculated duty divided by dutiable value is a historical effective-duty benchmark, not the official tariff rate. Charges are not a freight-only quote. The Census non-endorsement notice returned in metadata must be shown to users.
- UN Comtrade is disabled unless both `IMPEX_PROVIDER_UN_COMTRADE_ENABLED=true` and `IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE` are configured after written UNSD permission covering IMPEX's commercial use and redistribution.
- `UN_COMTRADE_API_KEY` only authenticates API requests; it does not grant data-use rights.
- The UN Comtrade public preview is limited to 500 records per request and its annual preview endpoint supports one period and one commodity code per request. The adapter therefore makes one request per selected year and waits between calls to respect the preview fair-use rate.
- Registered API queries are capped at 100,000 records by the adapter. Results at the cap are marked partial/truncated; do not treat them as exhaustive.
- Provider authentication, rate-limit, query and availability errors are returned distinctly. Provider credentials remain server-side.
- Every search response includes filter coverage. HS code, trade direction, reporter, partner and date range are applied when supported by the selected adapter. Container ID, vessel name/IMO and shipment status are operational tracking filters and are not applied by these aggregate trade-statistics providers; they are listed in `filter_coverage.not_applied_filters` and are never silently treated as applied.
- In all-eligible mode, each observation retains its provider identity and source URL. Cross-provider observations are not merged or deduplicated; reporter/partner direction and source-specific semantics remain distinct.

## API
Authenticated members with `procurement.read`:
- `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?q=pak` — default UN Comtrade reference.
- `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?provider=hmrc_uk_trade_info` — HMRC-native country codes.
- `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?provider=eurostat_comext` — ISO alpha-2 codes with EU-27 reporter eligibility.
- `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?provider=us_census_trade` — Census-native four-digit CTY_CODE values.
- `POST /api/businesses/{business_id}/trade-intelligence/searches`
- `GET /api/businesses/{business_id}/trade-intelligence/searches?page=1&page_size=20`
- `GET /api/businesses/{business_id}/trade-intelligence/searches/{search_id}?page=1&page_size=50`

Example search body:
```json
{
  "origin_country_code": 586,
  "destination_country_code": 756,
  "trade_direction": "export",
  "hs_code": "6302",
  "periods": ["2024", "2023"]
}
```

- HMRC and UN Comtrade use numeric codes up to 999; Eurostat uses ISO alpha-2 codes; U.S. Census uses four-digit CTY_CODE values. Use the reference endpoint for the selected provider.
Eurostat Comext example (ISO alpha-2 codes, EU-27 reporter):
```json
{
  "origin_country_code": "PK",
  "destination_country_code": "DE",
  "trade_direction": "import",
  "hs_code": "6302",
  "periods": ["2024-01", "2024-02"],
  "provider": "eurostat_comext"
}
```
 The reference includes names, ISO-2/ISO-3 codes, effective/expiry dates and group flags.
- `trade_direction` is `import` or `export`. IMPEX maps origin/destination to the correct Comtrade reporter/partner orientation and flow code (imports: reporter=destination, partner=origin, flow=M; exports: reporter=origin, partner=destination, flow=X).
- An advanced provider-level mode also accepts explicit `reporter_code`, `partner_code` and any supported `flow_code` for re-export/re-import analysis.
- `hs_code` accepts `TOTAL` or an HS 2-, 4- or 6-digit code.
- One to five annual periods are accepted.
- Search requests are rate limited to five per client IP per 15 minutes.

## Data and provenance
Country reference codes are refreshed from the official UN Comtrade reporter reference JSON and cached for seven days; stale cached data is served with a stale indicator if the provider is unavailable. Each search stores the exact filters, provider mode, retrieval time, result count and truncation metadata. Each returned record stores the original provider payload, exact provider request URL, period, numeric reporter/partner codes, optional ISO-3 codes, flow, HS code, trade value, USD currency, net weight, quantity, unit and estimation flag.

UN Comtrade preview records may omit ISO-3 codes; the numeric reporter and partner codes are retained and the ISO fields remain null rather than being guessed. Trade value uses the provider's `primaryValue` field and is labelled USD. Quantity and weight are kept as reported, including their estimation flag.

## Interpretation limits
- Statistics are reported merchandise trade aggregates, not live offers, supplier quotations or proof of an individual company's exports.
- Reported trade values and quantities may be estimated or revised by the reporting authority.
- Mirror statistics, reporting gaps, classification revisions, re-exports and valuation differences can affect comparisons.
- A capped result is explicitly marked partial. Users must not interpret a preview as a complete market census.
- Search history and results are business-scoped and require active business membership.

## Next provider work
Implement and validate aggregate adapters in priority order (HMRC OTS/RTS, Eurostat Comext with dataset/country exclusions, and U.S. Census) only after exact response schemas, coverage and commercial reuse have been verified. WTO TTD and UN Comtrade remain permission-gated. The product's separate shipment-intelligence filters (container ID, vessel name/IMO, shipment status and date range) require a licensed/official shipment or AIS/customs source and a separate provenance model. They are intentionally not fabricated from annual trade aggregates.
