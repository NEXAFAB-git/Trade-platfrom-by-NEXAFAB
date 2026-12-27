# Mercur Permission Resolver Design

Status: Design for the isolated spike. Validate dependency injection and behavior against the pinned Mercur/Medusa versions before implementation.

## Why this exists

Mercur's `IPermissionResolver` contract accepts an authenticated actor and the registered permission catalog. The vendor middleware then enforces the returned permission map.

The upstream implementation deliberately grants every permission if the `permissions` module is missing. The upstream integration test explicitly asserts this. IMPEX must not inherit that fallback.

## Required behavior

- Missing resolver: fail application startup or deny every protected request.
- Resolver exception: deny the request; never fall back to broad permissions.
- Unknown role: return an empty permission map.
- Missing seller membership: return an empty permission map.
- Stale or revoked membership: deny on the next request.
- Role grants must be derived from the server-side seller membership, never from a request body, header, query string, or client state.
- Use the authenticated `actor_id`, `seller_id`, and `seller_member_id` passed to `resolvePermissions`.
- Verify that the membership row matches both the actor and active seller.

## Role model to validate

Mercur currently defines these seller role values:
- `role_seller_administration`
- `role_seller_inventory_management`
- `role_seller_order_management`
- `role_seller_accounting`
- `role_seller_support`

Proposed IMPEX grants (exact keys must be reconciled with the permission catalog):

| Role | Intended access |
|---|---|
| Seller administration | Manage own seller profile, members, offers, products, orders, fulfillment, and payout account; no access to other sellers |
| Inventory management | View/edit own offers, product inventory, stock levels, and lead times; no member administration or payout management |
| Order management | View/manage own seller orders, fulfillments, shipping and returns; no payout-account or member administration |
| Accounting | View own orders, commission lines, payouts, and settlement information; no product or inventory edits |
| Support | View own orders and permitted customer/support context; no financial administration or product deletion |

This is an initial least-privilege proposal. Confirm exact operational responsibilities before finalizing role grants.

## Resolver module design

1. Register a custom Medusa module named exactly `permissions`, because Mercur resolves `PERMISSIONS_MODULE = "permissions"`.
2. Implement the `IPermissionResolver` interface from `@mercurjs/types`.
3. Inject the Mercur seller module service (or use an approved application-level query boundary) so the resolver can read the membership for the authenticated actor and active seller.
4. Query membership using both `seller_member_id` and `seller_id`; independently verify the `member_id` matches `actor_id`.
5. Map the verified role to a least-privilege permission map. Any catalog key not explicitly granted remains denied.
6. Register the module in `medusa-config.ts` and confirm the module is actually enabled at runtime.
7. Add a startup assertion so a missing resolver cannot silently reach Mercur's grant-all fallback.
8. Add audit logging for permission denials without logging tokens or sensitive record content.

## Buyer permissions are separate

Mercur's resolver is designed around its admin/vendor permission surfaces. IMPEX buyer-business authorization must be implemented separately:
- Resolve BuyerBusiness membership from the authenticated customer/user identity.
- Apply buyer business ownership filters to RFQs, quotes, messages, orders, and documents.
- Keep supplier quote visibility limited to the invited supplier and the buyer business.
- Do not assume Mercur's seller resolver automatically secures buyer-company resources.

## Test plan

- Unit tests for every role-to-permission mapping.
- Unknown role returns no permissions.
- Resolver failure denies access.
- Missing resolver fails closed.
- Membership mismatch (seller_member_id, seller_id, actor_id) denies access.
- Role changes take effect on the next request.
- Removed membership takes effect on the next request.
- Cross-seller ID substitution returns non-disclosing not-found/forbidden.
- Vendor UI hiding a button is not accepted as authorization evidence; test the API directly.
- Buyer-company isolation and RFQ/quote privacy are covered by the main authorization matrix.

## Implementation caveat

Medusa v2 modules are isolated. A custom permissions module must use a supported module dependency or workflow/query boundary to obtain seller membership data. Do not directly import another module's private model or access its database tables from a separate module. Verify the dependency injection contract in the POC before writing the resolver.
