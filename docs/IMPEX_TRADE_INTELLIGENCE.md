# IMPEX Trade Intelligence — Trade Statistics

## Current implementation boundary
This milestone provides source-backed annual merchandise trade statistics through the official UN Comtrade API. It is not a shipment-tracking feed and does not claim to identify individual containers, vessels, bills of lading or shipment status.

## Provider and data access
- Provider: UN Comtrade.
- Public preview is used when `UN_COMTRADE_API_KEY` is not configured.
- A configured subscription key switches the adapter to the registered data API.
- The public preview is limited to 500 records per request and its annual preview endpoint supports one period and one commodity code per request. The adapter therefore makes one request per selected year and waits between calls to respect the preview fair-use rate.
- Registered API queries are capped at 100,000 records by the adapter. Results at the cap are marked partial/truncated; do not treat them as exhaustive.
- Provider authentication, rate-limit, query and availability errors are returned distinctly. Provider credentials remain server-side.

## API
Authenticated members with `procurement.read`:
- `POST /api/businesses/{business_id}/trade-intelligence/searches`
- `GET /api/businesses/{business_id}/trade-intelligence/searches?page=1&page_size=20`
- `GET /api/businesses/{business_id}/trade-intelligence/searches/{search_id}?page=1&page_size=50`

Example search body:
```json
{
  "reporter_code": 586,
  "partner_code": 756,
  "flow_code": "X",
  "hs_code": "6302",
  "periods": ["2024", "2023"]
}
```

- `reporter_code` and `partner_code` are UN Comtrade numeric geographic codes; partner code `0` represents World.
- `flow_code` accepts the UN Comtrade flow codes.
- `hs_code` accepts `TOTAL` or an HS 2-, 4- or 6-digit code.
- One to five annual periods are accepted.
- Search requests are rate limited to five per client IP per 15 minutes.

## Data and provenance
Each search stores the exact filters, provider mode, retrieval time, result count and truncation metadata. Each returned record stores the original provider payload, provider source, period, numeric reporter/partner codes, optional ISO-3 codes, flow, HS code, trade value, USD currency, net weight, quantity, unit and estimation flag.

UN Comtrade preview records may omit ISO-3 codes; the numeric reporter and partner codes are retained and the ISO fields remain null rather than being guessed. Trade value uses the provider's `primaryValue` field and is labelled USD. Quantity and weight are kept as reported, including their estimation flag.

## Interpretation limits
- Statistics are reported merchandise trade aggregates, not live offers, supplier quotations or proof of an individual company's exports.
- Reported trade values and quantities may be estimated or revised by the reporting authority.
- Mirror statistics, reporting gaps, classification revisions, re-exports and valuation differences can affect comparisons.
- A capped result is explicitly marked partial. Users must not interpret a preview as a complete market census.
- Search history and results are business-scoped and require active business membership.

## Next provider work
The product's separate shipment-intelligence filters (container ID, vessel name/IMO, shipment status and date range) require a licensed/official shipment or AIS/customs source and a separate provenance model. They are intentionally not fabricated from annual trade aggregates.
