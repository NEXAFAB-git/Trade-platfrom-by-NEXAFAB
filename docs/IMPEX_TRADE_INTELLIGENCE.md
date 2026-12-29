# IMPEX Trade Intelligence — Trade Statistics

## Current implementation boundary
This milestone provides source-backed annual merchandise trade statistics through the official UN Comtrade API. It is not a shipment-tracking feed and does not claim to identify individual containers, vessels, bills of lading or shipment status.

## Provider and data access

**Licensing gate:** UN Comtrade data is not enabled for cross-tenant redistribution by default. Set `UN_COMTRADE_DATA_USE_AUTHORIZED=true` only after the operator has confirmed the required UNSD licence/permission for this deployment and its customer data-sharing model. Without this explicit setting, trade-statistics search, detail and analysis endpoints return HTTP 503. The official policy describes internal-use limits and requires permission/licensing for broader re-dissemination; see the [UN Comtrade data-use policy](https://uncomtrade.org/docs/policy-on-comtrade-data-use/).
- Provider: UN Comtrade.
- Public preview is used when `UN_COMTRADE_API_KEY` is not configured.
- A configured subscription key switches the adapter to the registered data API.
- The public preview is limited to 500 records per request and its annual preview endpoint supports one period and one commodity code per request. The adapter therefore makes one request per selected year and waits between calls to respect the preview fair-use rate.
- Registered API queries are capped at 100,000 records by the adapter. Results at the cap are marked partial/truncated; do not treat them as exhaustive.
- Provider authentication, rate-limit, query and availability errors are returned distinctly. Provider credentials remain server-side.

## API
Authenticated members with `procurement.read`:
- `GET /api/businesses/{business_id}/trade-intelligence/reference-countries?q=pak` — source-backed country/area codes, cached for seven days.
- `POST /api/businesses/{business_id}/trade-intelligence/searches`
- `GET /api/businesses/{business_id}/trade-intelligence/searches?page=1&page_size=20`
- `GET /api/businesses/{business_id}/trade-intelligence/searches/{search_id}?page=1&page_size=50`
- `GET /api/businesses/{business_id}/trade-intelligence/searches/{search_id}/analysis?top_n=20`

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

- `origin_country_code` and `destination_country_code` are UN Comtrade numeric country/area codes returned by the reference-countries endpoint. The reference merges official reporter and partner-area lists and includes names, ISO-2/ISO-3 codes, effective/expiry dates and group flags. Use `all` for one side to compare every reporting country or partner; both sides cannot be `all` in a single search.
- `trade_direction` is `import` or `export`. IMPEX maps origin/destination to the correct Comtrade reporter/partner orientation and flow code (imports: reporter=destination, partner=origin, flow=M; exports: reporter=origin, partner=destination, flow=X).
- An advanced provider-level mode also accepts explicit `reporter_code`, `partner_code` and any supported `flow_code` for re-export/re-import analysis.
- `hs_code` accepts `TOTAL` or an HS 2-, 4- or 6-digit code.
- One to five annual periods are accepted.
- The analysis endpoint returns annual value/weight trends, adjacent-year growth where both consecutive years exist, partner-market shares, HS-code breakdowns, quantity totals by unit and transparent trade-flow signals. `value_per_kg_usd` is a trade-value-to-weight ratio, not a supplier quotation or retail price.
- Search requests are rate limited to five per client IP per 15 minutes.

## Data and provenance
Country reference codes are refreshed from the official UN Comtrade reporter reference JSON and cached for seven days; stale cached data is served with a stale indicator if the provider is unavailable. Each search stores the exact filters, provider mode, retrieval time, result count and truncation metadata. Each returned record stores the original provider payload, exact provider request URL, period, numeric reporter/partner codes, optional ISO-3 codes, flow, HS code, trade value, USD currency, net weight, quantity, unit and estimation flag.

UN Comtrade preview records may omit ISO-3 codes; the numeric reporter and partner codes are retained and the ISO fields remain null rather than being guessed. Trade value uses the provider's `primaryValue` field and is labelled USD. Quantity and weight are kept as reported, including their estimation flag.

## Interpretation limits

- Positive import growth is a historical trade-flow indicator, not proof of consumer demand, profitability, buyer intent or future growth. No opaque opportunity score is generated.
- Statistics are reported merchandise trade aggregates, not live offers, supplier quotations or proof of an individual company's exports.
- Reported trade values and quantities may be estimated or revised by the reporting authority.
- Mirror statistics, reporting gaps, classification revisions, re-exports and valuation differences can affect comparisons.
- A capped result is explicitly marked partial. Users must not interpret a preview as a complete market census.
- Search history and results are business-scoped and require active business membership.

## Next provider work
The product's separate shipment-intelligence filters (container ID, vessel name/IMO, shipment status and date range) require a licensed/official shipment or AIS/customs source and a separate provenance model. They are intentionally not fabricated from annual trade aggregates.
