# IMPEX External Supplier Directory Intake

This buyer-private workflow complements the existing IMPEX Supplier Discovery and qualification features. It ingests business-only records from reviewed directory exports; it does not crawl directories or auto-create public supplier profiles.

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

List-valued fields use semicolon separators. Personal contact names, personal phone numbers and unsupported columns are rejected. For TDAP HEMS records, use only the company-level email under Company Details; do not copy the separate Contact Particulars person's email. Source URLs must match the source registry's allowed domains; evidence may also point to the candidate's official website. Duplicate source records and matching company-name/website pairs are skipped.

### Candidate APIs
- `GET /api/businesses/{business_id}/supplier-discovery/sources`
- `GET /api/businesses/{business_id}/supplier-candidates` with filters for country, province, city, supplier type, manufacturer claim, product category, HS code, source and review status.
- `POST /api/businesses/{business_id}/supplier-candidates/{candidate_id}/review` with `internal_research`, `contact_approved` or `rejected`.
- `POST /api/businesses/{business_id}/supplier-candidates/{candidate_id}/link` to link an existing supplier business.

Candidate records are private to the buyer business. Results prioritize Punjab-based candidates before other regions when no explicit location filter is supplied. Review actions are append-only. Contact approval is blocked until the source's data-use permission is reviewed. Linking requires an existing active supplier business with an active supplier role, approved company verification and a published supplier profile; the candidate and verified supplier website domains must match. IMPEX never auto-creates or publishes an unverified supplier from a directory record.

### Qualification and evidence
- `manufacturer_claimed` is a source-declared claim, not a verified fact.
- A chamber member, TDAP exhibitor or company directory entry is a sourcing lead only.
- Candidate linking does not replace the platform's company-verification process.
- No emails are sent by candidate import or review; outreach is a separate, explicitly authorized workflow.
