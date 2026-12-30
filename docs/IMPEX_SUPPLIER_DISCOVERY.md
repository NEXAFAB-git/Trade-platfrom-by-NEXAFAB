# IMPEX Supplier Discovery and Qualification

## Purpose and boundaries

Supplier Discovery turns existing catalog, supplier-profile, listing and importer-sourcing data into requirement-specific manufacturer/supplier matches and a buyer-owned qualification pipeline. It does not create another company identity, duplicate supplier catalog, scrape websites, verify supplier claims, or introduce RFQ, quote, order, payment, shipment or trade-intelligence workflows.

## Matching

An authenticated importer member can request matches for an active sourcing requirement. Candidate suppliers must have an active Business, approved company verification and a published supplier profile. Exporter profiles must also have readiness status `ready`. A candidate must match the requested catalog product, HS code, or (when no normalized reference exists) the declared product name/capability. Declared origin constraints and exporter destination-market declarations are applied as filters.

The deterministic 0–100 relevance score is composed from:
- Product relevance (exact catalog product, HS code, or declared name/capability).
- Declared origin compatibility.
- Exporter destination-market compatibility.
- Declared certification overlap.

Results include match reasons and unmet certification declarations. Certification and capability statements remain supplier-declared; this score is not independent verification, legal approval or a guarantee of fulfillment. The matcher uses only records already stored in IMPEX; it does not invent external suppliers or claim live external data coverage.

## Buyer qualification pipeline

Each importer can maintain a private qualification record for a discovered supplier against one sourcing requirement. Statuses are `shortlisted`, `contacted`, `qualified`, `rejected` and `archived`. The buyer may add private notes and update the status. Records are tenant-scoped, audited and retain the match score/reasons observed when shortlisted. A buyer's `qualified` status is its own assessment and is not a platform verification badge.

## APIs

- `GET /api/businesses/{business_id}/sourcing-requirements/{requirement_id}/matches?page=&page_size=`
- `GET /api/businesses/{business_id}/supplier-qualifications?requirement_id=`
- `POST /api/businesses/{business_id}/supplier-qualifications` with `supplier_business_id` and `sourcing_requirement_id` (optional `status`, `notes`)
- `PATCH /api/businesses/{business_id}/supplier-qualifications/{qualification_id}` with `status` and/or `notes`

Match and qualification reads require `procurement.read`; writes require `procurement.write`. A supplier can only be shortlisted if it is currently discoverable for the selected active requirement. Qualification records are visible only to the owning importer business.

## Operational limits

Matching currently evaluates at most 5,000 published supplier/listing rows per request. Publicly discoverable records are subject to existing company verification and publication controls. Production-scale search indexing, external manufacturer data providers, reviewer-driven supplier credential verification, outreach and RFQ workflows are separate future work and must be designed explicitly.
