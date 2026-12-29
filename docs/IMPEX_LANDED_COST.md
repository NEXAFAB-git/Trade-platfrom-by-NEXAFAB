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
