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

Replace the fallback with explicit denial:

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

## Delivery choice

Prefer an upstream Mercur fix if maintainers accept it. Otherwise maintain a small, version-pinned fork or a reproducible package patch in the IMPEX build. Do not rely on a manual edit inside `node_modules`, and do not ship until the patch is automatically applied and tested in CI.
