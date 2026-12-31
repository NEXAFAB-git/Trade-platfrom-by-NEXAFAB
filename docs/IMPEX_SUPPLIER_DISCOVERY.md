# IMPEX Supplier Discovery

This document covers two complementary sourcing capabilities: discovery of suppliers already registered on IMPEX, and buyer-private sourcing leads imported from approved external business directories.

---

## 1. Marketplace supplier discovery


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


---

## 2. External directory sourcing and evidence review


## Scope
This endpoint discovers suppliers already registered in the IMPEX marketplace. It is not a crawler of external business directories and does not invent companies or supplier credentials.

Only businesses that are active, company-verification approved, and have a published supplier profile are returned. Listings are restricted to active published records and active products.

## API
Authenticated buyer/importer business members:
- `GET /api/businesses/{business_id}/supplier-discovery`

Supported filters:
- `q` — supplier, company, product, listing or manufacturer-name search.
- `country` — supplier profile country.
- `province`, `city` — supplier profile region and city.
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


## External source registry and private candidate workflow

IMPEX also maintains a source registry and a buyer-private supplier-candidate workspace. It does not scrape directories automatically or claim that directory membership proves manufacturing capacity.

### Seeded public source registry
- TDAP HEMS Exhibitors Directory — official exhibitor directory; TDAP describes 175 exhibitors and company-submitted profile information. Exhibitor participation is not independent factory verification.
- Gujranwala Chamber General Body Members — the official page provides downloadable Excel/PDF member lists; record the snapshot date from the downloaded file and treat it as a membership lead list, not factory verification.
- Gujranwala Chamber Member Verification — official individual membership-number lookup.
- Sialkot Chamber Members Directory and General Body Members — official member-firm directory and member list.
- Buyer-entered manual submission — source/evidence supplied by the buyer.

All external sources are initially marked `not_reviewed` for data-use permissions. Their candidates can be retained for internal research, but cannot be approved for outreach until the source registry has been reviewed and changed to `contact_permitted` or `redistribution_authorized`. An operator records that decision and its evidence URL with `python manage.py review_supplier_source --code tdap_hems_exhibitors_2025 --data-use-status contact_permitted --terms-evidence-url [terms-or-permission-url] --notes [review-notes]`. Contact/redistribution approval requires an evidence URL. Membership, exhibitor status and supplier-declared manufacturer flags are not proof of manufacturing capacity.

### Candidate import CSV
`POST /api/businesses/{business_id}/supplier-candidates/import` as multipart form data:
- `source_code` — a code returned by the source registry.
- `file` — UTF-8 CSV, maximum 5 MB and 5,000 rows.

Required headers: `company_name,country_code,source_record_url`.

Optional supported headers: `province,city,supplier_type,website,public_business_email,manufacturer_claimed,employee_count,year_established,certifications,product_categories,hs_codes,profile_summary,source_record_id,evidence_url`.

List-valued fields use semicolon separators. Personal contact names, personal phone numbers and unsupported columns are rejected. For TDAP HEMS records, use only the company-level email under Company Details; do not copy the separate Contact Particulars person's email. Source URLs must match the source registry's allowed domains; evidence may also point to the candidate's official website. Duplicate source records and websites are skipped.

### Candidate APIs
- `GET /api/businesses/{business_id}/supplier-discovery/sources`
- `GET /api/businesses/{business_id}/supplier-candidates` with filters for country, province, city, supplier type, manufacturer claim, product category, HS code, source and review status.
- `POST /api/businesses/{business_id}/supplier-candidates/{candidate_id}/review` with `internal_research`, `contact_approved` or `rejected`.
- `POST /api/businesses/{business_id}/supplier-candidates/{candidate_id}/link` to link an existing supplier business.

Candidate records are private to the buyer business. Results prioritize Punjab-based candidates before other regions when no explicit location filter is supplied. Review actions are append-only. Contact approval is blocked until the source's data-use permission is reviewed. Linking requires an existing active supplier business with approved company verification and a published supplier profile; the candidate and verified supplier website domains must match. IMPEX never auto-creates or publishes an unverified supplier from a directory record.

### Qualification and evidence
- `manufacturer_claimed` is a source-declared claim, not a verified fact.
- A chamber member, TDAP exhibitor or company directory entry is a sourcing lead only.
- Candidate linking does not replace the platform's company-verification process.
- No emails are sent by candidate import or review; outreach is a separate, explicitly authorized workflow.
