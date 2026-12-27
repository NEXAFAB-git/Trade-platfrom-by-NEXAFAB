# Mercur fail-closed middleware patch

Status: required before IMPEX deployment. This is a patch specification for the pinned upstream source, not an applied or tested patch.

## Why a custom resolver is insufficient

In `packages/core/src/api/utils/permissions-middleware.ts` at reviewed Mercur commit `34abab32c76c96138820f64a83422624c579122a`, the middleware currently does:

```ts
if (!resolver || !actorId) {
  req.permissions = grantAll(catalog)
  req.permissions_enforced = false
  return next()
}
```

This means a correctly implemented resolver is bypassed if the authenticated actor ID is missing, and all permissions are granted if the module is not registered.

## Required replacement

Replace the fallback with explicit denial. The current draft patch also renames the middleware response parameter from `_res` to `res`, because the denial branches write an HTTP response. It moves resolver lookup inside `try` so dependency-resolution errors reach the error handler.

```ts
if (!actorId) {
  return res.status(401).json({
    type: "unauthorized",
    code: "MISSING_ACTOR_CONTEXT",
    message: "Authenticated actor context is required for protected routes.",
  })
}

if (!resolver) {
  return res.status(503).json({
    type: "server_error",
    code: "PERMISSIONS_NOT_CONFIGURED",
    message: "Permission enforcement is unavailable; protected request denied.",
  })
}
```

Remove the now-unused `grantAll` import. Do not set `permissions_enforced = false` on either branch. A failed module resolution already throws; it must continue to reach the error handler rather than granting access.

## Required regression tests

- Vendor request with no permissions module returns 503 and never reaches the route handler.
- Admin request with no permissions module returns 503 and never reaches the route handler.
- Vendor request with no actor ID returns 401 and never reaches the route handler, even when a resolver is registered.
- Admin request with no actor ID returns 401 and never reaches the route handler.
- Resolver exception reaches error handling and never reaches the route handler.
- Valid actor + resolver continues to enforce the returned permission map.
- Sellerless/onboarding routes intentionally excluded from the permission middleware continue to behave as designed.

The updated patch file is `mercur-core-fail-closed.patch`. A source review caught and corrected an earlier draft defect where the new branches referenced `res` while the upstream function parameter was named `_res`.

See [ROUTE_SECURITY_REVIEW.md](./ROUTE_SECURITY_REVIEW.md) for the sellerless-route exceptions, lifecycle behavior, and integration test requirements.

## Delivery choice

Prefer an upstream Mercur fix if maintainers accept it. Otherwise maintain a small, version-pinned Mercur source fork and change this middleware plus its existing Jest tests directly. The companion `MERCUR_FORK_PATCH_STRATEGY.md` records the delivery plan. Mercur's internal patch registry is intended for external Medusa packages; this middleware is Mercur's own source. Do not rely on a manual edit inside `node_modules`, and do not ship until the forked package is built and the core plus template integration tests pass.
