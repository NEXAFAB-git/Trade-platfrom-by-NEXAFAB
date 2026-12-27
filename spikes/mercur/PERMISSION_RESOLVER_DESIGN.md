# Mercur Permission Resolver Design

Status: Source-validated design for the isolated spike. Runtime implementation remains blocked pending a verified cross-module membership lookup path.

## Why this exists

Mercur's `IPermissionResolver` contract accepts an authenticated actor and the registered permission catalog. The vendor middleware enforces the returned permission map.

The upstream implementation has two fail-open paths:
- If the `permissions` module is not enabled, it calls `grantAll(catalog)` and sets `permissions_enforced = false`.
- If `auth_context.actor_id` is absent, it does the same, even if a resolver is configured.

The upstream vendor integration test explicitly expects all vendor permissions when the module is not configured. A resolver alone cannot close the missing-actor bypass because Mercur bypasses the resolver before calling it. IMPEX must close both paths with a verified startup/runtime guard or a narrowly maintained upstream patch/fork. A resolver exception is passed to Express error handling, not converted to a permission grant, but the resulting HTTP behavior still needs an integration test.

## Source-verified Mercur contracts

Reviewed upstream commit: `34abab32c76c96138820f64a83422624c579122a`.

- The resolver interface is `IPermissionResolver.resolvePermissions(actor, catalog): Promise<PermissionMap>`.
- The module registration key is exactly `permissions`.
- The basic template uses `withMercur({ modules: [...] })` and does not register a permissions module.
- `withMercur` appends project-provided module entries after its default modules. The permissions resolver must be explicitly registered in that array.
- `SellerMember` stores `seller_id`, `member_id`, `role_id`, and `is_owner`; the role is a plain string.
- The five current seller role values are defined by Mercur's `SellerRole` enum.
- The vendor middleware verifies seller membership for the active seller, but the team documentation explicitly says membership validation does not itself restrict routes by role.

## Required behavior

- Missing resolver: fail application startup or deny every protected request.
- Missing `auth_context.actor_id`: deny protected requests; never treat it as an anonymous grant-all case.
- Resolver exception: deny the request; never fall back to broad permissions.
- Unknown role: return an empty permission map.
- Missing seller membership: return an empty permission map.
- Stale or revoked membership: deny on the next request.
- Role grants must be derived from the server-side seller membership, never from a request body, header, query string, or client state.
- Verify that the membership row matches all three identifiers: `seller_member_id`, `seller_id`, and `actor_id` (which must equal the membership's `member_id`).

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

1. Register a custom Medusa module named exactly `permissions`.
2. Implement the `IPermissionResolver` interface from `@mercurjs/types`.
3. Resolve membership from trusted server-side data and verify `seller_member_id`, `seller_id`, and `member_id === actor_id`.
4. Map the verified role to a least-privilege permission map. Any catalog key not explicitly granted remains denied.
5. Register the module in `medusa-config.ts` using the `modules` array passed to `withMercur`; verify that the normalized config contains an enabled `permissions` entry at runtime.
6. Close the separate missing-actor fail-open path. A module-level resolver cannot do this by itself because Mercur skips the resolver when actor_id is absent. Evaluate a small upstream patch/fork or an earlier auth guard that is guaranteed to run before Mercur's permission middleware.
7. Add startup assertions and integration tests proving that missing module configuration and missing actor context cannot reach protected handlers.
8. Add audit logging for permission denials without logging tokens or sensitive record content.

## Critical Medusa integration question — still open

Medusa's module-isolation documentation says modules cannot access other modules' services/data models directly and recommends Query for cross-module reads. Query is normally resolved from the main application container; it is not listed among the default resources in a module's isolated container.

Therefore, do not assume a `permissions` module service can simply resolve Mercur's `seller` service or the application Query service. The next implementation gate is to prove a supported way to provide the permission module with a read-only membership lookup. If no supported dependency boundary exists, implement the lookup at an application-level boundary or maintain a small, reviewed Mercur patch; do not bypass module isolation by importing Mercur's private SellerMember model or querying its tables directly.


## Permission catalog findings

The reviewed core catalog defines permission keys and their allowed surfaces, but the role names are not wired to built-in permission presets. IMPEX must own and test that mapping. Important catalog keys include:

- Store/team: `store`, `members`, `members.invites`, `roles`, `roles.owner`.
- Commerce: `products`, `product_changes`, `offers`, `orders`, `orders.returns`, `orders.edits`, `orders.refunds`.
- Stock/fulfillment: `inventory_items`, `reservations`, `stock_locations`, `shipping_profiles`, `shipping_options`, `fulfillment_sets`.
- Finance: `payouts`, `payout_accounts`, `commission_lines`.
- Customer context: `customers`, `customer_groups`.

The `sellers`, `sellers.approval`, and `sellers.premium` keys are admin-only; do not grant them to vendor roles. Some child permissions declare prerequisites (for example, `payout_accounts` requires `payouts:view`, and `orders.returns` requires `orders:view`). The catalog validator checks those dependency definitions, but the resolver still needs explicit role grants. Do not grant `manage` by default or infer it from a role label.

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
- Missing actor ID cannot pass a protected route.
- Membership mismatch (`seller_member_id`, `seller_id`, `actor_id`) denies access.
- Role changes take effect on the next request.
- Removed membership takes effect on the next request.
- Cross-seller ID substitution returns non-disclosing not-found/forbidden.
- Vendor UI hiding a button is not accepted as authorization evidence; test the API directly.
- Buyer-company isolation and RFQ/quote privacy are covered by the main authorization matrix.

## Implementation caveat

No resolver code has been committed yet. The dependency-injection boundary and the missing-actor bypass must be resolved before implementation. The isolated spike remains unmerged.
