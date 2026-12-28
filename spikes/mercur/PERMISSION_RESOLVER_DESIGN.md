# Mercur Permission Resolver Design

Status: Source-validated design and implemented seller resolver prototype. Seller resolver source, middleware fail-closed patch, and seller unit tests passed pinned Mercur CI run #3. Live application/database/HTTP runtime validation remains a blocking gate; buyer-business validation is tracked separately.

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
- Seller status `open`: apply the verified seller role's grants.
- Seller status `pending_approval`: restrict grants to onboarding-only actions, intersected with the member's own role grants.
- Seller status `suspended`, `terminated`, or unknown: deny operational permissions.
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

## Seller membership lookup — supported injection path identified

The reviewed Mercur Seller module registers its main service under the key `seller`. Its service is built with the `SellerMember` model and exposes the generated `listSellerMembers` method. Medusa documents a supported `dependencies` property on a module registration; the dependency's main service is injected into the custom module service constructor under the module key.

The spike prototype therefore uses this configuration:

```ts
{
  resolve: "./src/modules/permissions",
  dependencies: ["seller"],
  options: { admin_actor_ids: [...] },
}
```

The resolver receives `seller` in its constructor, calls `listSellerMembers` with all three identity filters (`id`, `seller_id`, and `member_id`), and separately reads the seller's `status` through `listSellers`. It verifies the returned record again before reading `role_id`. This uses the supported Seller module service and does not import Mercur's private model or query its tables.

This dependency is a deliberate coupling to Mercur's Seller service API. Medusa warns that injected module dependencies can break if the dependency is not provided or its API changes; pin versions and cover this boundary with integration tests.

## RBAC and admin surface

- Mercur's reviewed `withMercur` wrapper does not enable the `rbac` feature flag by default. Its release notes say RBAC is opt-in. The POC configuration must explicitly set `featureFlags: { rbac: true }`.
- The resolver serves both vendor and admin permission surfaces. The spike prototype uses an explicit `IMPEX_ADMIN_ACTOR_IDS` allowlist for platform-wide admin permissions. No authenticated admin actor receives broad access merely because the session is valid.
- Seller roles only receive explicit vendor-surface grants. Admin-only catalog keys (such as seller approval and premium management) are never included in vendor grants.

## Remaining upstream blocker: missing resolver / missing actor fail-open

The dependency injection path solves membership lookup, but it does not solve Mercur's middleware fallback. The upstream middleware bypasses the resolver and grants all permissions if either the resolver is missing or `auth_context.actor_id` is absent.

The spike now includes `permissions/FAIL_CLOSED_PATCH.md`, which specifies the minimal upstream change and regression tests. IMPEX must maintain a version-pinned Mercur fork/patch or obtain an upstream fix. A custom resolver alone cannot close this branch.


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

The seller resolver implementation is committed under `permissions/src/modules/permissions/`; its unit tests passed the seller-only pinned CI run. The fail-closed middleware patch is applied and regression-tested in the CI checkout. The buyer-business module has since been added and is undergoing its own CI validation. None of these checks proves live PostgreSQL, HTTP route, or full IMPEX runtime integration. The isolated branch remains unmerged.
