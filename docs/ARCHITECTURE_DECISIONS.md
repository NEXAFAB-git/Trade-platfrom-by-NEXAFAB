# IMPEX Architecture Decisions

Status: Initial engineering principles. The technology stack is not yet locked.

## 1. Start with a modular monolith
Keep deployment and operations straightforward while separating domain boundaries. Split services only when measured scale, reliability, or team ownership requires it.

Suggested domain boundaries:
- Identity and business accounts
- Marketplace/catalog and supplier profiles
- RFQs and orders
- Trade Intelligence
- Landed Cost
- Shipment Management
- Notifications and audit history

## 2. Keep external providers behind adapters
External trade-data, shipping, email, and payment providers must be accessed through replaceable adapters. Preserve provider identifiers, source URLs, timestamps, and relevant provenance.

## 3. Make calculations explainable
Landed-cost calculations must be deterministic, versioned where appropriate, and covered by tests. Display assumptions and distinguish indicative estimates from official customs decisions.

## 4. Enforce tenant isolation server-side
Every business-owned record and API operation must be authorized against the authenticated user's business access. Never rely on frontend filtering as a security boundary.

## 5. Treat security as a baseline
- Hash passwords with a modern password-hashing algorithm.
- Verify email ownership before enabling the relevant account capabilities.
- Use secure password-reset tokens with expiry and single-use semantics.
- Keep secrets out of source control.
- Validate inputs and authorize every protected operation.
- Record security-relevant and business-critical events appropriately.

## 6. Database and migrations
Use explicit schema migrations. Add indexes based on actual query patterns. Preserve referential integrity and define ownership relationships clearly.

## 7. Stack selection remains provisional
Potential candidates include a TypeScript web frontend, a Python/FastAPI API, and PostgreSQL, with Redis or a message broker only where justified. Confirm choices after repository and reusable-code audits.

## 8. Reuse policy
Before adopting code from any existing NEXAFAB or third-party repository, inspect:
- Actual source code and tests
- License and distribution obligations
- Maintenance activity and security posture
- Dependency health
- Compatibility with IMPEX's domain model

Prefer small, well-understood components over copying an entire unrelated application.
