# Mercur vendor and admin route security review

Reviewed upstream commit: `34abab32c76c96138820f64a83422624c579122a`.

Status: source review only. No runtime tests have been executed against a bootstrapped Mercur application.

## Global middleware order

The vendor catch-all applies, in order:

1. Vendor CORS handling and restricted-field filtering.
2. Member authentication, except explicitly classified sellerless routes.
3. Active seller membership/context resolution, except sellerless routes.
4. Vendor permission resolution, except sellerless routes.

The admin catch-all applies permission resolution and core-route permission enforcement to `/admin/*`.

This order is important: the IMPEX resolver must consume the server-created `seller_context`, not a seller ID or role supplied in a request body.

## Explicit sellerless routes

Mercur intentionally skips the vendor catch-all authentication/context/permission chain for these marketplace-level routes, while each route has its own authentication or public-route handling:

- `/vendor/sellers` (GET/POST): seller membership listing and seller registration.
- `/vendor/stores` (GET): pre-seller store discovery.
- `/vendor/sellers/handle-availability` (GET).
- `/vendor/sellers/select` (POST): independently checks that the authenticated member belongs to the requested seller before changing the session's selected seller.
- `/vendor/members/invites/accept`: invitation acceptance.
- Plugin-declared unauthenticated routes discovered by Mercur.

These are not covered by the permission resolver. Before production, audit every installed plugin route in this exception set and verify its own authentication, membership, token, and ownership checks. Do not add operational business routes to this list.

## Seller lifecycle behavior

- Mercur's `ensureSellerMiddleware` checks the current seller membership on every request and does not rely on a cached authorization result.
- Pending-approval sellers pass the generic seller-context middleware so onboarding can continue.
- Suspended and terminated sellers are blocked from normal vendor routes.
- The only explicit inactive-seller exception is GET `/vendor/sellers/me`, which is self-scoped so the vendor panel can display the suspension/termination notice.
- IMPEX's resolver narrows pending sellers to onboarding grants and returns no operational permissions for suspended, terminated, or unknown statuses.
- POST `/vendor/sellers/me` requires `store:edit`; the self-profile GET is intentionally readable without an operational grant.

The onboarding allowlist is still a product/security decision and must be checked against the actual screens and workflows. In particular, payout-account and shipping setup permissions must not expose payout execution or live fulfillment.

## Seller ID and member ID scoping

Mercur applies path guards to seller and member management routes:

- `ensureSellerIdParamMiddleware` requires the route's seller ID to match the authenticated seller context.
- `ensureSellerMemberParamMiddleware` requires a target member ID to belong to that same seller.

The IMPEX resolver independently verifies the exact seller-membership tuple (membership ID, seller ID, member ID) before assigning role grants. Keep both layers; neither should replace the other.

## Fail-closed requirement

Mercur's current middleware grants the full permission catalog when the resolver is missing or the actor ID is absent, then marks permissions as unenforced. Route-level `requirePermission` middleware intentionally skips enforcement when `permissions_enforced` is false. The IMPEX resolver alone therefore cannot secure the application.

The patch in `mercur-core-fail-closed.patch` must be applied to the pinned core source/package and tested. It now explicitly names the response parameter `res`; the previous draft referenced `res` while the upstream function named it `_res`, which would not compile.

The legacy fallback in `canAssignAdministration` also relies on `permissions_enforced`; this is safe only after the fail-closed middleware patch is active on all non-sellerless vendor routes.

## Required integration tests

- Missing resolver: protected vendor and admin routes return 503; route handlers do not run.
- Missing actor context: protected vendor and admin routes return 401; route handlers do not run.
- Resolver resolution error: error handler receives the error; route handler does not run.
- Pending seller: onboarding screens/actions work, but offers, inventory operations, orders, refunds, and other operational routes are denied.
- Suspended/terminated seller: only the self-profile status read remains available; operational routes are denied.
- Seller status changes and membership revocation take effect on the next request.
- Cross-seller seller ID substitution and cross-seller member ID substitution are rejected.
- Sellerless registration, selection, invite acceptance, and plugin routes retain their own independent security checks.
- All authenticated vendor routes declare a permission requirement unless explicitly documented as a narrowly scoped self-read or onboarding exception.

## Decision

Keep the spike isolated. Do not merge or expose it until the patched middleware, resolver, route exceptions, role catalog, buyer-company isolation, RFQ privacy, and commerce flows pass automated integration tests.
