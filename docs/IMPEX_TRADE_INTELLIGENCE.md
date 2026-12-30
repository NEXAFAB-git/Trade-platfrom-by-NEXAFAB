# IMPEX Trade Intelligence — Trade Statistics

## Current implementation boundary
Trade Intelligence now has three source adapters: HMRC UK Trade Info aggregate OTS for UK-reported monthly trade, Eurostat Comext DS-045409 for EU-27 reporter monthly trade, and UN Comtrade for annual trade. All are disabled for customer-facing use until their respective data-use prerequisites are recorded and providers are explicitly enabled. The normalized storage contract accepts annual `YYYY` and monthly `YYYY-MM` periods, retains provider-native country codes, classification/revision metadata, suppression status, currency and valuation basis. U.S. Census and WTO remain catalogued candidates; their adapters are not yet implemented. Eurostat Comext DS-045409 is implemented for monthly EU-27 reporter queries but remains disabled pending dataset/reporter commercial-reuse review. This is not a shipment-tracking feed and does not identify individual containers, vessels, bills of lading or shipment status.

## Provider selection and data access
- Provider capability and activation state are centralized in `identity/provider_registry.py`.
- `GET /api/businesses/{business_id}/trade-intelligence/sources` returns business-scoped provider capabilities, coverage, granularity and activation status without exposing credentials.
- Search requests may include an optional `provider` code. Omitting it uses automatic selection; explicit selection never silently falls back.
- Annual and monthly periods cannot be mixed in one search. Automatic selection chooses HMRC for UK reporter code 826 with numeric partner codes and monthly periods; Eurostat for EU-27 reporter ISO alpha-2 codes with ISO alpha-2 partners and monthly periods; UN Comtrade for numeric country codes and annual periods. Explicit provider selection never silently falls back.
- HMRC queries use aggregate OTS rows only, are limited to UK reporter code 826, and map partner countries using HMRC's `CountryCodeNumeric`. Import partner semantics are country of dispatch, not necessarily origin; export partner semantics are destination. Values are GBP and suppression index is preserved.
- HMRC requires `IMPEX_PROVIDER_HMRC_ENABLED=true` plus an operator review reference after confirming OTS dataset reuse under the Open Government Licence.
- Eurostat Comext accepts ISO alpha-2 reporter/partner codes and monthly periods for EU-27 reporters only. It stores trade value in EUR and converts the source `QUANTITY_IN_100KG` indicator to kilograms. It preserves JSON-stat status flags and source revision metadata.
- Eurostat requires `IMPEX_PROVIDER_EUROSTAT_ENABLED=true` plus an operator review reference for the selected DS-045409 reporter series. The adapter's EU-27 reporter restriction reduces, but does not replace, the required dataset-specific commercial-use review.
- UN Comtrade is disabled unless both `IMPEX_PROVIDER_UN_COMTRADE_ENABLED=true` and `IMPEX_PROVIDER_UN_COMTRADE_PERMISSION_REFERENCE` are configured after written UNSD permission covering IMPEX's commercial use and redistribution.
- `UN_COMTRADE_API_KEY` only authenticates API requests; it does not grant data-use rights.
- The UN Comtrade public preview is limited to 500 records per request and its annual preview endpoint supports one period and one commodity code per request. The adapter therefore makes one request per selected year and waits between calls to respect the preview fair-use rate.
- Registered API queries are capped at 100,000 records by the adapter. Results at the cap are marked partial/truncated; do not treat them as exhaustive.
- Provider authentication, rate-limit, query and availability errors are returned distinctly. Provider credentials remain server-side.

## API
Authenticated members with `procurement.read`:
- `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?q=pak` — source-backed country/area codes, cached for seven days.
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

- Numeric country codes are used for HMRC and UN Comtrade. Eurostat requires ISO alpha-2 codes; both countries must use the same code system in one search.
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
