# IMPEX RFQ and Supplier Quotation Workflows

## Purpose
This milestone exposes authenticated RFQ and supplier-quotation workflows on the canonical IMPEX PostgreSQL schema. RFQs and quotations remain IMPEX-owned business records. Saleor is not used to authorize, store or negotiate them.

## Business rules
- An RFQ can be created only by an active business member with `procurement.write` and an active importer trade role.
- RFQs contain 1–50 active catalog products and invite 1–100 unique, active supplier businesses.
- Every invited supplier must have an active supplier trade role, approved company verification and a published supplier profile.
- RFQ details and quotations are private to their buyer business and invited supplier business.
- A supplier must be an active member with procurement write permission, have an approved/published supplier profile, and hold an invitation to quote.
- A supplier quote must price every RFQ item exactly once. Product, requested quantity, unit and offer ownership are checked server-side; the selected offer must be currently valid and satisfy MOQ.
- One active quote per supplier per RFQ is enforced by a database partial unique index. A supplier can submit a new numbered revision while the RFQ remains open; the prior quote is marked superseded, not overwritten. Declining an invitation prevents a subsequent quote.
- RFQ status can be changed from open to closed or cancelled.
- Quote revisions form an immutable chain with revision number, superseded quote ID and supplier revision note. Buyers can compare all versions; only the current submitted version can be accepted.
- Buyer acceptance locks the RFQ, validates the quote and supplier again, awards exactly one quote, marks competing submitted quotes not selected, and creates an immutable accepted-commercial snapshot including the accepted revision metadata.
- RFQ creation, invitation decline, quote submission and RFQ status changes produce audit events.

## APIs
All routes require an authenticated active business membership.

Buyer business:
- `GET /api/businesses/{business_id}/rfqs?page=1&page_size=20&status=open`
- `POST /api/businesses/{business_id}/rfqs`
- `GET /api/businesses/{business_id}/rfqs/{rfq_id}`
- `PATCH /api/businesses/{business_id}/rfqs/{rfq_id}` with `{"status":"closed"}` or `{"status":"cancelled"}`
- `GET /api/businesses/{business_id}/rfqs/{rfq_id}/quotes`

RFQ creation accepts destination country, optional requested delivery date and buyer details, supplier business IDs, and 1–50 items containing product ID, quantity, unit and specifications.

Supplier business:
- `GET /api/businesses/{business_id}/rfq-invitations?page=1&page_size=20`
- `GET /api/businesses/{business_id}/rfq-invitations/{rfq_id}` (invited suppliers only; includes product specifications)
- `POST /api/businesses/{business_id}/rfq-invitations/{rfq_id}/response` with `{"action":"decline"}`
- `POST /api/businesses/{business_id}/rfqs/{rfq_id}/quotes`
- `GET /api/businesses/{business_id}/rfqs/{rfq_id}/quotes` (supplier sees only its own quote; buyer sees all quotes for its RFQ)
- `POST /api/businesses/{business_id}/rfqs/{rfq_id}/quotes/{quote_id}/revisions` (supplier submits a new version; prior submitted version becomes superseded)
- `POST /api/businesses/{business_id}/rfqs/{rfq_id}/quotes/{quote_id}/accept` (buyer accepts one current submitted quote)

A supplier quote contains one line per RFQ item: RFQ item ID, supplier listing ID, offer price ID, currency, unit price, unit, quantity, validity date and delivery terms, with optional notes.

## Security and data handling
- Authorization is resolved from the existing active business membership and role-permission matrix.
- Buyer RFQs are queried by buyer business ID; supplier invitations and quotes are queried by supplier business ID and invitation relation.
- Supplier listing/offer ownership, publication and company verification are checked on quote submission.
- Request bodies and collection sizes are bounded; database constraints remain the final integrity boundary.
- No public RFQ endpoint is exposed.
- No production database or Saleor environment is modified by this feature.

## Not included
Multi-party chat negotiation, payments, documents and notifications remain separate modules. Supplier-specific IMPEX orders, trade statistics, landed cost and shipment tracking are implemented on separate development branches; Saleor order synchronization is not included.
