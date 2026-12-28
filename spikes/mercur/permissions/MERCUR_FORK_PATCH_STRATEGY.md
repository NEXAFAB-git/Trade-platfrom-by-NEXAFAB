# Mercur fail-closed change: integration strategy

Reviewed Mercur source: commit `34abab32c76c96138820f64a83422624c579122a`, package `@mercurjs/core@2.5.1`.

## Preferred delivery

The permission middleware being corrected is part of Mercur itself:

`packages/core/src/api/utils/permissions-middleware.ts`

The matching unit tests already live beside it:

`packages/core/src/api/utils/__tests__/permissions-middleware.unit.spec.ts`

For this change, prefer a small, version-pinned Mercur source fork (or an upstream pull request if maintainers accept the security correction). Edit the middleware and its existing Jest unit tests directly in that fork, then build and publish the forked `@mercurjs/core` package to a controlled registry. Pin the exact fork commit/package version in the IMPEX API.

Do not ship a manual edit to `node_modules`, and do not rely on an untracked runtime patch.

## Why not put this particular diff in Mercur's patch registry?

Mercur's `packages/core/src/patches` mechanism is designed to patch external Medusa packages that expose no extension hook. The fail-open middleware is Mercur's own source code. Changing it directly in the Mercur fork is simpler and makes the source, tests, and release artifact agree.

The fork must also preserve Mercur's own patch-loader behavior for its existing Medusa compatibility patches. Run the Mercur core unit tests and the generated basic-template integration tests after the change.

## Required code behavior

In `resolvePermissionsMiddleware(surface)`:

1. Validate the permission catalog as upstream does.
2. If `req.auth_context.actor_id` is absent, return HTTP 401 with `MISSING_ACTOR_CONTEXT`.
3. Resolve the configured `permissions` module inside a `try`; forward resolution errors to `next(error)`.
4. If the module is absent or disabled, return HTTP 503 with `PERMISSIONS_NOT_CONFIGURED`.
5. Only then construct the actor and call `resolvePermissions`.
6. Keep resolver exceptions on the normal error path.
7. Never call `grantAll` or set `permissions_enforced = false` for protected routes.

The proposed implementation and upstream regression-test diffs are kept separately in:

- `mercur-core-fail-closed.patch`
- `mercur-core-fail-closed-tests.patch`

They are review artifacts, not applied changes.

## Version and release gate

- Pin Mercur source commit and the matching Medusa dependency range.
- Apply the source change and regression tests in the fork.
- Run the existing Mercur core unit suite.
- Run the generated basic template build and HTTP integration suite.
- Verify the forked package actually contains the changed middleware.
- Verify missing resolver and missing actor cases return 503/401 on both vendor and admin protected routes.
- Verify no sellerless onboarding route has accidentally been moved into the protected catch-all or vice versa.
- Record the immutable fork commit and package integrity in the IMPEX lockfile.

Until those checks pass, the fail-closed change remains a proposed source patch, not a deployed security control.
