# IMPEX Importer Entity

## Purpose
The importer is a first-class business capability attached to the existing canonical Business identity. It is not a separate account or duplicate company record. A business may be both importer and supplier.

## Scope
- Importer business role and profile.
- Importer sourcing requirements.
- Reuse of canonical products and HS-code references.
- Membership-based authorization and tenant isolation.
- No RFQ, quotation, order, payment, shipment, trade-data ingestion or AI functionality in this milestone.

## Business role
`impex_business_trade_role` stores business-level `importer` and `supplier` capabilities independently of user membership roles. Saving an importer profile activates the importer role. Migration `0011_importer_entity.sql` backfills supplier role rows without changing supplier profiles or listings. Migration `0012_business_contacts.sql` reconciles each supplier role to the actual supplier publication state (`published` → active, `draft` → inactive, `suspended` → suspended), and independently reconciles importer role state to the importer profile lifecycle.

## Importer profile
One-to-one with canonical `impex_buyer_business`. Fields include importer type, importing countries, destination markets, preferred origins, product categories, annual import volume band, preferred trade terms and profile status. Country collections and sourcing origins use normalized two-letter country codes. Profile defaults to draft; authorized procurement writers can move it between draft, active and suspended. Active or shared sourcing requirements require an active importer profile, and a suspended profile cannot create new requirements. Commercial preferences are private to authorized business members.

## Sourcing requirements
Each requirement belongs to an importer business and may reference an existing catalog product and/or HS code. It stores product name, specifications, quantity/unit, optional target price/currency, origin countries, destination country, required certifications, target delivery date, lifecycle status and visibility. Product/HS references are optional so an importer can describe an item before catalog normalization is available.

Requirements are private by default. The `shared` visibility flag records explicit publication intent, but this milestone does not add a public discovery endpoint. Requirement edits are intentionally limited to lifecycle status, visibility and target delivery date; commercial specifications are immutable after creation to preserve sourcing intent.

## APIs

Authenticated business-member APIs:

- `GET /api/businesses/{business_id}/importer-profile`
- `PUT /api/businesses/{business_id}/importer-profile`
- `GET /api/businesses/{business_id}/sourcing-requirements`
- `POST /api/businesses/{business_id}/sourcing-requirements`
- `GET /api/businesses/{business_id}/sourcing-requirements/{requirement_id}`
- `PATCH /api/businesses/{business_id}/sourcing-requirements/{requirement_id}`

Profile and requirement reads require `procurement.read`; writes require `procurement.write`. Authorization is resolved from active membership in the specified business. Non-members receive the existing not-found response, and insufficient permissions receive 403.

## Migration
Forward-only migrations `0011_importer_entity.sql` and `0012_business_contacts.sql`. Existing supplier roles are reconciled to publication state; importer and supplier lifecycle updates remain independent. Apply only through `python database/schema/apply.py` against an explicitly selected database. No production database was changed by this PR.

## Non-goals
No replacement of supplier marketplace, no duplicate business identity, no public importer directory, no supplier discovery, no trade intelligence, no RFQ/quotation integration, no frontend changes and no AI.
