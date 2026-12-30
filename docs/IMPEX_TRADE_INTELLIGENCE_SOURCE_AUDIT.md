# IMPEX Trade Intelligence — Free-Source Eligibility Audit

Audit date: 2026-12-30  
Repository baseline: `main` at `ae3a41cc2381c1df09f35b5905a93d555c0a418a`  
Status: Source and architecture audit only. No Trade Intelligence implementation or database migration has been applied.

## 1. Scope and constraints

The initial Trade Intelligence filter set is fixed:

1. HS Code / Product
2. Import / Export
3. Origin Country
4. Destination Country
5. Container ID
6. Vessel Name / IMO
7. Shipment Status
8. Date Range

The initial release must use free sources only. "Free to access" is not treated as permission to redistribute or commercially exploit data. Every adapter must have a source-specific reuse decision, attribution rule, coverage description, freshness statement and correction/removal policy before activation.

Trade statistics and shipment tracking are different data products:
- Trade statistics are aggregated import/export observations for a reporting period and reporter/partner geography.
- Shipment tracking is an operational record/event associated with a physical shipment, container or vessel.

An aggregate trade observation must never be presented as an individual shipment, container movement, vessel position or live status.

## 2. Repository findings

At the audit baseline:
- Trade Intelligence exists in product scope and the domain model, but there is no Trade Intelligence application module, provider adapter, trade-observation table, search route or integration test suite.
- `impex/urls.py` currently includes authentication, business invitations, businesses and catalog routes only.
- `impex_hs_code` is a versioned, jurisdiction-aware reference table. `impex_product` references it optionally. The migration creates the structures but does not seed a complete authoritative HS dataset.
- Supplier Discovery matches registered and published IMPEX supplier records. It is not external trade-flow or shipment intelligence.
- The existing membership authorization helper resolves access from active business membership and named role permissions. Existing business mutations use transaction boundaries and append `impex_audit_event` records.
- The canonical PostgreSQL migration runner is `database/schema/apply.py`. Migrations are ordered, immutable and forward-only. Main and spike databases must use the same migration chain; production must not be used for development or CI.
- Existing integration tests use isolated PostgreSQL-backed fixtures and Django's test client. The current schema CI applies migrations to isolated main/spike/test databases and runs the integration suites.

## 3. Source eligibility

### 3.1 HMRC UK Trade Info — eligible candidate for UK-reported trade statistics

Official endpoints:
- API documentation: https://www.uktradeinfo.com/api-documentation/
- Terms: https://www.uktradeinfo.com/terms-and-conditions
- Data methodology and coverage: https://www.uktradeinfo.com/trade-data/help-with-using-our-data/

Evidence:
- The REST API is open access and does not require an authorization header.
- It provides Overseas Trade Statistics (OTS), Regional Trade Statistics (RTS), imports, exports, commodities and related feeds.
- HMRC states that OTS is published monthly and contains product/partner-country import/export values and weights; port information is also available for OTS.
- The OTS endpoint exposes commodity, country, flow type, month, port and suppression dimensions. Flow types distinguish EU imports/exports from non-EU imports/exports; imports/exports must not be collapsed without preserving this distinction.
- HMRC applies suppression categories that can hide country, port, quantity or even the full record. The adapter must preserve suppression metadata and must not interpret a suppressed/missing value as zero.
- The API has a 40,000-item response limit with pagination and a 60-request-per-minute rate limit.
- Most UK Trade Info content is Crown copyright and published under the Open Government Licence (OGL), subject to stated exceptions. The terms also describe content-removal requests, including company-data removal.

Initial use decision:
- Candidate for aggregate OTS/RTS trade observations. HMRC's current terms say most content is under OGL, permit reproduction and caching by other websites/apps, and require checking exemptions for any content not under OGL.
- Use only aggregate OTS/RTS endpoints for the initial release. Explicitly exclude the /Trader, /Import and /Export record-level endpoints and any trader/company names, addresses or postcodes. HMRC provides a redaction process for company data, so the adapter must not create a second trader identity dataset.
- Keep the initial feed at aggregate product/geography/period level; verify each dataset's OGL status and attribution before activation.
- Preserve the source's exact partner-country semantics. Do not relabel a partner as an unqualified "origin" or "destination" if the source defines it differently for a flow.
- Port-related statistical fields do not constitute vessel identity, container tracking or live shipment events.

### 3.2 Eurostat Comext — eligible with reporter/dataset restrictions

Official endpoints:
- Trade database: https://ec.europa.eu/eurostat/web/international-trade-in-goods/database
- API guide: https://ec.europa.eu/eurostat/en/web/user-guides/data-browser/api-data-access/api-introduction
- Reuse policy: https://ec.europa.eu/eurostat/help/copyright-notice

Evidence:
- Eurostat states that reuse of its statistical data and metadata for commercial or non-commercial purposes is authorised with source acknowledgement.
- Comext provides detailed recent and historical international trade-in-goods data and bulk-download files.
- Eurostat's reuse policy contains explicit exceptions: third-party-origin data, non-EU/EFTA/candidate-country data, specified Swiss and Liechtenstein declared trade, and Austrian declared trade at CN8 detail are not commercially reusable under the general permission.

Initial use decision:
- Candidate only for datasets and observations whose metadata and declaring-country status pass the Eurostat reuse exceptions.
- Apply an explicit allowlist/denylist to reporter-country and classification detail before ingestion. Do not treat "Comext" as one blanket licence.
- Preserve dataset code, DOI or stable source URL, retrieval time, reporting period, reporter, partner and product classification version.
- Do not mix excluded observations into commercial results.

### 3.3 U.S. Census Bureau Data API — conditional candidate for U.S.-reported aggregates

Official references:
- International trade datasets: https://www.census.gov/data/developers/data-sets/international-trade.html
- API terms: https://www.census.gov/data/developers/about/terms-of-service.html
- HS exports endpoint: https://api.census.gov/data/timeseries/intltrade/exports/hs
- HS imports endpoint: https://api.census.gov/data/timeseries/intltrade/imports/hs

Evidence:
- The Census API terms expressly permit developers to build services that search, display, analyze and retrieve Census Bureau data.
- The monthly international-trade datasets cover January 2010 to present, are updated monthly, and provide import/export series by HS code and trading partner. Historical values are revised annually.
- The HS exports and imports variable dictionaries expose country code/name, HS commodity code/description, commodity aggregation level, year/month, monthly/YTD value and quantity, and (for imports) additional general-import/consumption measures. The exports endpoint also distinguishes containerized-vessel value/weight aggregates; these are not container identifiers or shipment records.
- All current Census Data API requests require a registered API key; the key is obtained through a free registration process and must remain server-side.
- Applications using the API should display the Census Bureau's required non-endorsement notice.
- The terms prohibit using or combining data to identify an individual person, household, business or other entity, and prohibit false representation of source content.

Initial use decision:
- Conditional candidate for aggregate U.S. import/export statistics, after validating the exact international-trade dataset, query dimensions, rate limits and dataset-specific terms.
- Do not attempt to identify individual importers/exporters or join aggregate data with other sources to infer a named trader.
- Display the required Census disclaimer and preserve the source attribution.
- Do not describe this as global trade coverage: it is U.S.-reported data.

### 3.4 Excluded or blocked sources

| Source | Decision | Reason |
|---|---|---|
| UNCTAD TRAINS / WITS TRAINS | Exclude from customer-facing commercial redistribution pending written permission | TRAINS terms allow free use only when data are not sold or otherwise commercially exploited and prohibit dissemination in other tools without written permission. |
| UN Comtrade | Exclude from customer-facing commercial redistribution pending appropriate written permission/licence | UN Comtrade data are copyrighted and re-dissemination through commercial applications is restricted; free API access does not remove the restriction. |
| Global Fishing Watch API | Exclude | Official API terms state API access is for non-commercial purposes. |
| AISHub | Not eligible at present | Access is contribution-gated and requires a qualifying user-operated AIS receiver; raw AIS messages/positions/tracks cannot be redistributed. Reconsider only if IMPEX operates a qualifying receiver and the permitted derived-use model is separately reviewed. |
| Commercial vessel/container tracking APIs | Exclude | They are outside the free-only constraint. No verified free, globally complete, commercially reusable container-tracking feed has been established in this audit. |
| Unofficial scraping | Prohibited | Do not scrape websites or bypass access controls to substitute for an unavailable API or licence. |

## 4. Filter coverage contract

The eight filters remain part of the product contract, but coverage is source- and dataset-specific.

| Approved filter | Aggregate trade-statistics coverage | Initial behavior |
|---|---|---|
| HS Code / Product | Supported where the source publishes product classifications; granularity varies (for example HS6 or national extensions). | Match only the source's declared classification and version. Do not imply a universal classification equivalence. |
| Import / Export | Supported by OTS/Comext/Census trade-flow datasets. | Normalize flow while retaining the source's original flow code and definition. |
| Origin Country | Partial. Sources often publish reporter/partner relationships; partner semantics depend on import/export and the reporting methodology. For example, U.S. imports expose a country field, while UK OTS has a partner-country dimension with source-specific flow definitions. | Expose only when source semantics can be mapped safely; retain the original reporter/partner roles. |
| Destination Country | Partial for the same reason. | Do not infer a destination from a generic partner field without documenting the source's flow-specific definition. |
| Container ID | Not supported by aggregate trade statistics. | Keep the filter visible in the product contract, but return an explicit unsupported/no-coverage state unless a separately licensed public shipment source is approved. |
| Vessel Name / IMO | Not supported by the selected aggregate trade-statistics sources. | Do not invent vessel links or imply AIS coverage. |
| Shipment Status | Not supported by aggregate trade statistics. | Do not synthesize customs trade flow into an in-transit/delivered status. |
| Date Range | Supported at the source's reporting-period granularity (often monthly or quarterly), not as a shipment event timestamp. | Return the actual period granularity and available range; do not imply day-level precision. |

A search response must identify which filters were applied, which were unsupported, and the source coverage/freshness limitations. Unsupported filters must not silently be ignored.

## 5. Provenance and data-handling requirements

Every imported observation must retain, where provided:
- provider and dataset/feed identifier;
- source record identifier or stable source key;
- source URL or dataset DOI;
- licence/reuse classification and required attribution text;
- retrieval timestamp;
- source publication/update timestamp;
- reporter country and partner country as separate source dimensions;
- original flow code and original product classification/code;
- reported period and its granularity;
- source-reported values/units and normalized values/units separately;
- normalization/schema version.

Do not store or redistribute raw source payloads when the source terms prohibit it. Retain only the minimum fields needed for the permitted use. Support source correction, withdrawal and removal without rewriting unrelated source observations.

## 6. Architecture direction — pending implementation review

Recommended separation:
- `trade_intelligence/` — provider-neutral domain contracts, source registry, query validation and normalization.
- `trade_intelligence/providers/` — one adapter per approved provider/dataset family.
- Aggregate trade observations must be modeled separately from Shipment and ShipmentEvent.
- Saved TradeSearch criteria remain private to the owning business and must use existing active-membership authorization. Public/reference observations must not accidentally inherit another business's ownership.
- Use bounded pagination, parameterized SQL, request timeouts, explicit upstream error mapping and provider rate-limit handling.
- Keep provider credentials server-side where required. Do not introduce paid dependencies, Celery/Redis or a new framework merely to fetch the first datasets.
- Do not add a schema migration until source contracts, country/flow semantics, deduplication keys, update strategy and removal behavior are validated with fixtures.

## 7. Next implementation gate

Before the first provider adapter is enabled:
1. Verify real API responses and metadata for the exact UK OTS/RTS, Eurostat and Census datasets selected.
2. Record each dataset's licence/attribution and source-specific exclusions in code/configuration.
3. Build fixture-based parsers and normalization tests before network integration.
4. Decide whether the first release ingests a bounded historical window or queries/cache-fetches on demand.
5. Define source update/revision handling and deterministic deduplication.
6. Implement the provider-neutral aggregate observation contract and source coverage response.
7. Only then add a forward-only SQL migration, API routes and PostgreSQL-backed tenant-isolation tests.

No production database changes are authorized by this audit. This document is an engineering eligibility assessment, not legal advice or a guarantee that every source dataset is commercially reusable.
