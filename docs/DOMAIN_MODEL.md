# IMPEX Domain Model

Status: Canonical logical data model. Physical PostgreSQL migrations are maintained under `database/schema/`; update this model and its migration history together when domain contracts change.

## 1. Identity and business accounts

### User
Represents an individual IMPEX login identity.
- Stable IMPEX user ID
- Normalized, unique email address
- First and last name (optional profile attributes)
- Email verification timestamp and account status
- Created/updated timestamps
- Authentication credentials, password hashing, verification tokens and reset tokens are managed by the IMPEX Python identity service or configured identity provider; they are not duplicated in the IMPEX User table.

The IMPEX domain entity remains `User`. A stable identity-provider issuer/subject maps to the IMPEX User ID; Saleor internal user IDs are not used as IMPEX primary keys.

### Business
Represents a legal or trading entity using IMPEX.
- Stable UUID
- Legal/display name
- Country and business profile details
- Verification/review status
- Created/updated timestamps

### BusinessMembership
Connects users to businesses.
- Globally unique membership ID
- Business ID and User ID
- Business-scoped member number (for example, MEM-000001); the database enforces uniqueness on (business_id, member_number), so different businesses may independently have the same sequence
- Role and membership status
- Invitation/acceptance timestamps

A user may belong to more than one business unless a later product rule explicitly restricts this. All private business data must be authorized through an active membership. Frontend filtering is not a security boundary.

### BusinessContact and BusinessContactAssignment
A Business owns one shared contact directory. A contact is a person/business point of contact, not a login identity and not a separate company. Role assignments independently connect a contact to the Importer or Exporter capability and store responsibility, visibility, primary selection and active/inactive state. One contact may serve both roles; each role may publish a different primary contact. Deactivation preserves historical references. Public visibility is evaluated server-side and does not follow merely from the existence of a contact record.

## 2. Marketplace
### Product
A normalized product concept with name, description, category, and optional HS-code references. Do not assume every product has one universally correct HS code; classification may require review.
### SupplierListing
A business-owned offer to supply a product, with supplier business, product reference, listing status, origin/manufacturing details where declared, minimum order quantity and lead-time fields where known.
### OfferPrice
A price statement attached to a listing with amount/currency, unit basis, quantity breaks if supplied, validity period and source/verification status. Never compare prices without normalizing currency, unit basis, quantity, and relevant commercial terms.

## 3. RFQ and order workflow
### RFQ
A buyer-business request for quotation with status, requested delivery destination, requested date, and buyer-visible details.
### RFQItem
Product, quantity, unit, specifications, and optional supporting documents.
### RFQInvitation
Supplier business invited to respond, with response status and timestamps.
### SupplierQuote / SupplierQuoteItem
A supplier's priced response with currency, unit basis, validity, delivery terms, and notes. Keep original quote data and normalized comparison values distinct.
### Order / OrderItem
An accepted commercial transaction between buyer and seller businesses. Preserve the accepted quote snapshot so later listing or quote edits do not rewrite agreed terms.

## 4. Trade Intelligence
### TradeSearch
Stores a user's saved search criteria. The initial filter set remains exactly:
1. HS Code / Product
2. Import / Export
3. Origin Country
4. Destination Country
5. Container ID
6. Vessel Name / IMO
7. Shipment Status
8. Date Range
### TradeRecord
A normalized import/export or shipment-data record with source identifiers, source URL/provider, retrieval timestamp, source update timestamp where available, and raw-source reference or controlled snapshot. Keep source-reported values separate from normalized values.

## 5. Landed Cost
### CostScenario
A user's saved calculation inputs: product/HS classification, origin, destination, quantity, unit, currency, and applicable commercial assumptions.
### CostComponent
An itemized component such as goods value, freight, insurance, duty, tax, handling, or other declared charges.
### RateSnapshot
The exchange rate, tariff/duty source, and effective date used by a calculation.
Every result retains calculation version, input snapshot, currency/unit basis, source/effective dates, assumptions/missing inputs, and itemized result components. Estimates must be distinguished from official customs assessments or binding rulings.

## 6. Shipment Management
### Shipment
A shipment associated with an order where applicable, with parties, route, container/vessel references, current status, and expected/actual milestones where known.
### ShipmentEvent
Append-only event history with event type, event time, received time, source, source identifier, location if provided, and evidence/provenance.
The main dashboard query returns active shipments and current statuses only. Completed/delivered shipments belong in a separate Shipment History view.

## 7. Cross-cutting records
### SourceProvenance
Tracks provider/source, source record ID, source URL, retrieval time, source update time, and normalization version for imported data.
### AuditEvent
Tracks security-relevant and business-critical actions with actor, business context, action, target, timestamp, and safe metadata. Do not store passwords, tokens, or unnecessary sensitive payloads.

## 8. Data isolation and visibility
- Public approved supplier listings may be discoverable according to product policy.
- RFQs, supplier responses, orders, cost scenarios, and business documents are private to authorized business members unless explicitly shared.
- Enforce access checks on every API operation and background job.
- Background jobs must carry explicit business/tenant context.
- Avoid a generic `tenant_id` added mechanically to every table; define ownership and sharing rules per domain entity, then enforce them consistently.

## 9. Open questions for proof of concept
- Whether commerce engine company accounts and multi-business memberships fit IMPEX without expensive enterprise extensions.
- Whether RFQ and quote workflows can be modeled cleanly as extensions without forking core code.
- How multi-currency offers and quantity/unit normalization should be represented.
- Whether trade-data records should live in a separate schema/service from commerce data.
- Which shipment status vocabulary and terminal-state rules are required by selected data providers.
