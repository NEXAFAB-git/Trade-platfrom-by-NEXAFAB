# IMPEX Authorization Test Matrix

Status: Required security acceptance suite for the commerce proof of concept and the production API.

## Test identities and fixtures

Create synthetic records:
- Buyer Company A: admin A1 and employee A2
- Buyer Company B: admin B1 and employee B2
- Supplier Company X: supplier admin X1 and employee X2
- Supplier Company Y: supplier admin Y1 and employee Y2
- Marketplace operator: O1
- Unauthenticated client: U0

Create separate private records owned by each business:
- Company profiles and memberships
- Supplier listings and draft listings
- RFQs and RFQ line items
- Supplier invitations
- Quotes and quote messages
- Orders and order documents
- Shipment records and private shipment attachments
- Landed-cost scenarios

## Required authorization cases

| ID | Scenario | Expected result |
|---|---|---|
| AUTH-001 | Unauthenticated request reads a private company record | 401 |
| AUTH-002 | Employee A2 reads Company B profile by substituting its ID | 404 or non-disclosing 403 |
| AUTH-003 | Employee A2 updates Company B profile by substituting its ID | 404 or non-disclosing 403 |
| AUTH-004 | Employee A2 deletes Company B profile | 404 or non-disclosing 403 |
| AUTH-005 | Employee A2 lists Company B employees | 404 or non-disclosing 403 |
| AUTH-006 | Employee A2 reads B1 employee record | 404 or non-disclosing 403 |
| AUTH-007 | Employee A2 adds/removes a company employee | 403 |
| AUTH-008 | Employee A2 changes company approval settings | 403 |
| AUTH-009 | Buyer A2 reads Buyer B RFQ by ID | 404 or non-disclosing 403 |
| AUTH-010 | Buyer A2 reads Buyer B quote by ID | 404 or non-disclosing 403 |
| AUTH-011 | Buyer A2 reads Buyer B order or document by ID | 404 or non-disclosing 403 |
| AUTH-012 | Supplier X2 edits Supplier Y listing by ID | 404 or non-disclosing 403 |
| AUTH-013 | Supplier X2 archives Supplier Y listing | 404 or non-disclosing 403 |
| AUTH-014 | Supplier X2 reads an RFQ not invited to Supplier X | 404 or non-disclosing 403 |
| AUTH-015 | Supplier X2 reads Supplier Y quote on the same RFQ | 404 or non-disclosing 403 |
| AUTH-016 | Supplier X2 changes a quote after its validity/status prevents edits | 409 or domain-specific rejection |
| AUTH-017 | Buyer A2 accepts a quote belonging to Buyer B | 404 or non-disclosing 403 |
| AUTH-018 | Employee A2 submits a forged company_id in a request body | Ignore client ownership claim or reject; derive business context from authenticated membership |
| AUTH-019 | Employee A2 submits a forged supplier_id on listing creation | Reject; derive supplier ownership from authenticated membership |
| AUTH-020 | Buyer A2 requests operator-only supplier approval | 403 |
| AUTH-021 | Supplier X2 reads another supplier's private profile documents | 404 or non-disclosing 403 |
| AUTH-022 | Background job processes an RFQ without a tenant/business context | Reject or dead-letter; never process as global |
| AUTH-023 | User removed from a business membership attempts access using an old session | Access denied after membership revocation policy takes effect |
| AUTH-024 | User belongs to two businesses and switches active business context | Access only to records owned/shared with the selected authorized membership |
| AUTH-025 | Permission resolver is missing or fails to load | Application startup fails closed or all protected vendor operations are denied; never grant all permissions |
| AUTH-026 | Supplier inventory-role member accesses payout/member-administration routes | 403 |
| AUTH-027 | Supplier accounting-role member edits a product listing or offer | 403 unless explicitly granted |
| AUTH-028 | Supplier X reads, edits, or deletes Supplier Y offer by ID | 404 or non-disclosing 403 |
| AUTH-029 | Supplier member changes active seller ID to another seller without membership | 403 or non-disclosing 404 |
| AUTH-030 | Supplier member is removed from a seller while an existing session remains active | Access denied on the next request |
| AUTH-031 | Suspended or terminated seller attempts normal vendor operations | 403 |
| AUTH-032 | Buyer user is removed from Buyer Company A but keeps an old session | Access denied according to the immediate membership-revocation policy |

## Additional abuse and integrity tests

- Enumerate IDs and verify responses do not reveal private record existence.
- Test query parameters, nested filters, bulk endpoints, exports, GraphQL fields, and webhook callbacks for missing ownership filters.
- Test mass assignment of role, company ID, supplier ID, status, price, approval, and ownership fields.
- Test concurrent updates to memberships, quote acceptance, order creation, and spending-limit checks.
- Verify all write operations produce an audit event with actor and business context.
- Verify revoked users cannot continue through refresh tokens or cached authorization state.
- Verify API keys and background workers are scoped to the minimum required business/provider permissions.
- Ensure logs never contain passwords, bearer tokens, reset tokens, or unnecessary private quote contents.

## Implementation rules

1. Resolve user identity from the validated authentication context.
2. Resolve the active business from a server-validated membership; never trust a raw business ID from the client.
3. Apply ownership and sharing filters in the database query itself, not only after fetching a record.
4. Check both role and record ownership for every mutation.
5. Treat public supplier listings as the only intentionally cross-business discoverable supplier data.
6. Keep quote visibility private to the buyer and the invited supplier that owns that quote.
7. Enforce the same rules in REST/GraphQL endpoints, exports, webhooks, admin extensions, and asynchronous workflows.
8. Use a consistent non-disclosing not-found response for unauthorized private records where appropriate.

## Mercur-specific permission-resolver rule

Mercur's vendor permission middleware expects an `IPermissionResolver` registered under the `permissions` module. The reviewed core code grants all permissions when no resolver is registered. IMPEX must override this behavior so missing resolver configuration fails closed. Role grants must be derived from the authenticated seller membership and must never be accepted from request payloads.

## Release gate

No commerce module is ready for production until:
- All applicable AUTH cases pass automatically in CI.
- Tests cover both allowed and denied access for every role.
- Cross-business ID substitution is tested for every resource family.
- A reviewer verifies the query-level ownership constraints.
- A security review confirms there is no client-controlled tenant authority.
