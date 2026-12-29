# IMPEX Supplier Discovery

## Scope
This endpoint discovers suppliers already registered in the IMPEX marketplace. It is not a crawler of external business directories and does not invent companies or supplier credentials.

Only businesses that are active, company-verification approved, and have a published supplier profile are returned. Listings are restricted to active published records and active products.

## API
Authenticated buyer/importer business members:
- `GET /api/businesses/{business_id}/supplier-discovery`

Supported filters:
- `q` — supplier, company, product, listing or manufacturer-name search.
- `country` — supplier profile country.
- `type` — manufacturer, trader, distributor, exporter or service_provider.
- `manufacturer_only=true|false` — include only suppliers declaring manufacturer capability, or exclude them.
- `product_id`, `category_id`, `hs_code_id` — match published product listings.
- `origin_country` — filter by listing origin country.
- `capability`, `certification` — match declared supplier profile values.
- `page`, `page_size` — bounded pagination.

Results include supplier profile facts, declared capabilities/certifications, published listing count, up to five matching listings, and the current valid offer where one exists.

## Qualification semantics
- Company verification approved means the platform's company-verification workflow approved the business identity documents; it does not independently certify product quality or manufacturing capacity.
- Supplier type, manufacturer flag, capabilities and certifications are supplier-declared profile/listing data.
- Match reasons identify the source facts and filters; no opaque numeric fit score or unsupported "verified manufacturer" claim is generated.
- Discovery source is explicitly identified as the IMPEX verified supplier marketplace.

## Data isolation
The requesting buyer business must have an active membership with `procurement.read`. Results include only public, verified supplier profiles and public published listings. No supplier private contact data, private business records, RFQs or unpublished offers are exposed.
