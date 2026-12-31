# IMPEX Landed Cost Estimation

## Purpose and limits
This module stores business-scoped, versioned landed-cost estimate snapshots. It is a deterministic estimate engine, not a customs assessment, tariff ruling, tax filing or binding legal determination.

The initial engine deliberately does not invent import duty or tax rates. Users supply the duty and tax percentages and their source/assumption. Official tariff integrations are a separate provider milestone.

## Currency conversion
- Input components may each use their own currency.
- Values are converted into the requested base currency using the Frankfurter v2 reference-rate API.
- Same-currency conversion uses a rate of 1 without a network request.
- Every component stores the rate, source, effective date and retrieval timestamp used for the calculation.
- FX rates are reference/mid rates, not executable bank quotes or necessarily the customs authority's required accounting rate.
- If the FX provider is unavailable or has no rate for a currency, the scenario is not saved.

## Calculation version 1.0.0
Input component types:
- `goods_value` (required)
- `freight` (required for a complete estimate)
- `insurance` (required for a complete estimate)
- `handling` (optional)
- `other_charges` (optional)

All input amounts are converted to the base currency and rounded to six decimal places using half-up rounding.

Generic formula:
- Customs value = goods value + freight + insurance.
- Import duty = customs value × user-supplied duty rate / 100.
- Import tax = (customs value + import duty) × user-supplied tax rate / 100.
- Known subtotal = all supplied cost components + any duty and tax that can be calculated.
- Estimated total is returned only when freight, insurance, duty rate and tax rate are supplied and all calculations can be completed. Otherwise the result is marked partial and `estimated_total` is null.

This tax base is a generic calculation convention. Actual valuation, tariff line, exemptions, preferential origin, additional duties, tax base, VAT/GST, fees and Incoterm responsibilities vary by jurisdiction and transaction. The Incoterm is recorded but does not change the initial formula.

## APIs
Authenticated business members:
- `GET /api/businesses/{business_id}/landed-cost-scenarios?page=1&page_size=20`
- `POST /api/businesses/{business_id}/landed-cost-scenarios`
- `GET /api/businesses/{business_id}/landed-cost-scenarios/{scenario_id}`

Create body fields:
- `name`, optional `product_id` and/or `hs_code_id`
- `origin_country`, `destination_country`, `quantity`, `unit`, `base_currency`, optional `incoterm`
- Optional `duty_rate_pct`, `duty_rate_source`, `tax_rate_pct`, `tax_rate_source`
- `components.goods_value` with amount and currency; optional freight, insurance, handling and other_charges objects with amount and currency.

Scenario and component rows retain input, formula version, output, FX source/effective date/retrieval timestamp and completeness metadata. Snapshots are protected against rewrite by a database trigger. A new estimate is a new immutable scenario; no in-place recalculation is exposed.

## Data and safety
- Read/write operations require active membership in the requested business.
- Scenarios are private to their business.
- Catalog product and HS-code references must be active.
- Amounts are non-negative, quantities positive, currency codes validated and decimal precision bounded to the database scale.
- FX provider failures return an error and do not persist a partial scenario.
- No production database or external customs system is modified.


## Official tariff reference engine (migration 0019)

The official tariff layer is a versioned reference-data capability, not an automated live customs lookup. The source registry is seeded with:
- Swiss Federal Customs Tares free-data delivery (CH).
- Pakistan FBR customs tariff publications (PK).

Both sources start as `not_reviewed`. No schedule can be imported until an operator records a data-use decision and evidence:
```bash
python manage.py review_tariff_source --code ch_tares_duty_rates --data-use-status attribution_required --terms-evidence-url https://www.bazg.admin.ch/en/tares-free-data-delivery-on-customers-request --notes "Record the reviewed official licence and attribution conditions."
python manage.py review_tariff_source --code pk_fbr_customs_tariff_2026_27 --data-use-status public_official --terms-evidence-url https://fbr.gov.pk/categ/laws/144 --notes "Record the reviewed official publication and reuse conditions."
```
These are operator decisions, not a claim that IMPEX has already completed legal/licensing review. The command records the evidence URL, reviewer, timestamp and notes.

### Normalized CSV import

After the source is reviewed, an operator may import an official source export normalized to this CSV schema:
`source_version,jurisdiction_country,origin_country,hs_code,tariff_line_code,description,effective_from,effective_until,component_code,component_name,component_kind,rate_type,ad_valorem_pct,specific_amount,specific_currency,specific_unit,source_url,data_status,coverage_status,source_record_id,legal_reference,source_notes`

Required columns: `source_version,jurisdiction_country,hs_code,tariff_line_code,description,effective_from,component_code,component_name,rate_type,source_url,data_status`.

Supported component types:
- `ad_valorem`: percentage in `ad_valorem_pct`.
- `specific`: amount and currency plus a supported basis: `kg_gross`, `100kg_gross`, `kg_net`, `100kg_net`, `piece`, or `litre`.
- `compound`: both an ad-valorem percentage and a specific amount/basis.
- `exempt` and `unknown`: no numeric rate.
- `component_kind` distinguishes `customs_duty`, `additional_customs_duty`, `regulatory_duty`, `excise`, `import_tax`, `fee` and `other`. It defaults to `customs_duty` only for a normalized base customs-tariff CSV; imports from sources containing multiple kinds must set it explicitly.

Only `customs_duty` components are currently added to the calculated import-duty total. Additional customs duty, regulatory duty, excise, import tax and fees are retained with provenance but reported as requiring a jurisdiction-specific calculation rule; they are never silently added to the wrong tax base. This intentionally keeps the estimate partial until the relevant legal formula is implemented and reviewed.

`coverage_status` is one of `partial`, `base_duty_only`, or `complete_duty_components`. Only an explicitly complete schedule can contribute to a complete landed-cost result. A partial/base-duty-only schedule may calculate known components, but the result remains partial and names `tariff_component_coverage` as missing. The import command validates source domains, jurisdiction, dates, rate types, currency and units; it accepts up to 20,000 rows and records rejected rows without importing malformed records.

Example:
```bash
python manage.py import_tariff_rates --source-code ch_tares_duty_rates --csv /path/to/normalized-tares.csv
```

### APIs
- `GET /api/businesses/{business_id}/tariffs/sources`
- `GET /api/businesses/{business_id}/tariffs/rates?destination_country=CH&origin_country=PK&hs_code=630260&as_of=2026-12-30`

Rate lookup requires exactly one of `hs_code` or `tariff_line_code`, supports bounded results and returns source/version, legal reference, effective dates, data-use status, coverage status and duty components. The lookup is a tariff-line candidate only; it does not make a legally binding HS classification or prove preferential origin.

### Landed-cost integration
A scenario may supply `tariff_schedule_id`, `tariff_as_of`, `gross_weight_kg` and/or `net_weight_kg`. When a schedule is selected:
- The destination, origin and effective date must match the scenario.
- The source must be active and operator-cleared; manual-review records are not calculable.
- The schedule's HS code/tariff line must match the selected canonical product/HS-code prefix where one is supplied.
- A user-entered `duty_rate_pct` cannot be combined with `tariff_schedule_id`.
- Specific duties use the declared quantity/weight basis and a persisted Frankfurter FX reference rate where the duty currency differs from the scenario base currency.
- The immutable scenario snapshot retains the exact tariff schedule/version/source/coverage and per-component calculation breakdown.

The tax formula remains the generic v1 estimate and is not a substitute for destination-specific customs valuation, VAT/GST, excise, anti-dumping, safeguard, regulatory or preferential-origin rules. Official data must be normalized and reviewed by an operator; no rates are fabricated or silently inferred.
