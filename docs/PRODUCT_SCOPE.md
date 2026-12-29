# IMPEX Product Scope

## Product objective

Build a B2B international trade platform that helps businesses discover products and suppliers, research trade flows, estimate landed costs, and manage active shipments.

## Initial modules

### 1. Marketplace
- Product and supplier discovery
- Supplier and product profiles
- Offer comparison
- Requests for quotation (RFQs)
- Order workflow foundations

### 2. Trade Intelligence
Initial filters are fixed to:
1. HS Code / Product
2. Import / Export
3. Origin Country
4. Destination Country
5. Container ID
6. Vessel Name / IMO
7. Shipment Status
8. Date Range

Do not add further initial filters without explicit approval. Search results should retain source and retrieval metadata where available.

### 3. Landed Cost
- Itemize the inputs and components used in an estimate.
- Show assumptions, currency, and data sources.
- Distinguish estimates from official customs assessments.
- Keep calculations deterministic and testable.

### 4. Shipment Management
- Main dashboard displays current/active shipment information and statuses only.
- Completed and delivered shipments appear in a separate Shipment History view.
- Preserve shipment event history and source provenance.

## Accounts and business identity
- Email/password registration and sign-in
- Email verification required
- Secure password hashing using a suitable password-hashing algorithm
- Password recovery and reset
- Unique user identifiers
- Users associated with business accounts
- Enforce business-level data isolation on the server
- Social login and OTP login are excluded from the initial release

## Delivery milestones
1. Repository and reusable-component audit
2. Development environment and project skeleton
3. Database foundation and account/business model
4. Authentication, verification, and password reset
5. Marketplace foundations
6. Trade Intelligence and landed-cost foundations
7. Active shipment dashboard, history, tests, and deployment readiness

Each milestone must be implemented and tested before it is treated as complete.
