# IMPEX Architecture Decisions

Status: Python-backend direction approved; Saleor integration is the next proof-of-concept decision.

## 1. Frontend and backend separation
- Keep the existing TypeScript frontend unchanged.
- All IMPEX-owned backend application logic is Python.
- No TypeScript, Node.js or JavaScript backend runtime is part of the target architecture.
- Saleor Core is Python/Django commerce software. Its separate TypeScript Dashboard is frontend code and is acceptable.

## 2. IMPEX domain backend
Start with a Python modular monolith. Django is the leading framework candidate because of its mature ORM, authentication, admin and transaction model; confirm the final framework/API layer in the Saleor proof of concept. Avoid introducing multiple Python web frameworks without a measured need.

Domain boundaries: identity/business accounts; supplier profiles and verification; vendor ownership; RFQs and quotes; Trade Intelligence; Landed Cost; Shipment Management; notifications/audit/provenance; Saleor integration.

## 3. Saleor boundary
- Integrate through GraphQL APIs, Apps and webhooks.
- Keep custom IMPEX code outside Saleor Core; do not fork Saleor for ordinary extensions.
- Saleor may own commerce catalog, checkout, orders, warehouse inventory and fulfillment where accepted by the POC.
- IMPEX owns trade-specific workflows and records.
- Privileged GraphQL calls and App tokens stay in server-side Python services.

## 4. Database ownership
- IMPEX owns its canonical PostgreSQL database and SQL migration history.
- Saleor owns a separate PostgreSQL database and internal schema.
- Never share tables or ORM models between the two applications.
- Main and spike IMPEX environments use separate physical databases with identical canonical SQL migrations.
- Synchronize through APIs, webhooks and idempotent jobs, never direct cross-database writes.

## 5. Identity and authorization
- IMPEX owns business accounts, memberships, supplier identity and business-level authorization.
- Evaluate a shared OIDC identity provider for IMPEX and Saleor.
- Map identity-provider issuer/subject to a stable IMPEX User ID and Saleor customer/staff identities.
- Saleor channel permissions are soft visibility controls, not a tenant-security boundary.
- Enforce buyer/supplier object ownership server-side on every operation.

## 6. Providers and asynchronous work
Put trade-data, shipment, email and bank providers behind replaceable Python adapters. Use durable webhook intake, idempotency and outbox/retry processing. Celery/Redis is a candidate where justified, not a mandatory dependency.

## 7. Payments
IMPEX does not hold buyer or supplier funds initially. Use sandbox/mock bank APIs for payment initiation, status and reconciliation. Clearly label simulated transactions. No live split payments, escrow or payouts without separate approval.

## 8. Domain boundaries and release
Landed-cost calculations remain deterministic and versioned. External vessel/container tracking remains an IMPEX domain; Saleor fulfillment is not shipment intelligence. Test against disposable databases before production.
