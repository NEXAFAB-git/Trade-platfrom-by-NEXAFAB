# Permission resolver prototype

Status: seller resolver source and unit tests passed pinned Mercur CI run #3. This validates compilation and unit tests in the pinned upstream checkout, not a bootstrapped application, live database, or HTTP runtime.

## Files

- `src/modules/permissions/index.ts`: registers the service under the exact `permissions` module key expected by Mercur.
- `src/modules/permissions/service.ts`: resolves the authenticated vendor membership and seller lifecycle status through the injected Mercur seller service; pending sellers receive onboarding-only grants, open sellers receive role-based grants, and suspended/terminated sellers receive no operational grants.
- `src/modules/permissions/role-policy.ts`: explicit role-to-catalog grants with prerequisite enforcement.
- `role-policy.test.ts` and `service.test.ts`: seller role-policy and resolver unit tests; passed in pinned Mercur CI run #3.
- `mercur-core-fail-closed.patch`: corrected version-pinned patch draft for the upstream grant-all fallback.
- `mercur-core-fail-closed-tests.patch`: upstream middleware regression-test patch for missing resolver/actor and resolver errors.
- `FAIL_CLOSED_PATCH.md`: explanation and required middleware regression tests.
- `ROUTE_SECURITY_REVIEW.md`: source-level review of vendor/admin middleware, sellerless route exceptions, seller lifecycle handling, and path scoping.
- `MERCUR_FORK_PATCH_STRATEGY.md`: recommended delivery path for the fail-closed correction in a version-pinned Mercur fork.

## Registration

In the API package's `medusa-config.ts`, add the permissions module to the existing `withMercur({...})` config:

```ts
module.exports = withMercur({
  featureFlags: {
    seller_registration: true,
    rbac: true,
  },
  modules: [
    // Keep the existing Mercur UI, file, and other module entries.
    {
      resolve: "./src/modules/permissions",
      dependencies: ["seller"],
      options: {
        admin_actor_ids: (process.env.IMPEX_ADMIN_ACTOR_IDS ?? "")
          .split(",")
          .map((id) => id.trim())
          .filter(Boolean),
      },
    },
  ],
});
```

The module dependency injects the main `seller` service into the `permissions` module. The service uses the supported `listSellerMembers` and `listSellers` service methods to verify membership and lifecycle status; it does not import Mercur's private SellerMember/Seller models or query their tables.

## Important limitations / gates

1. The role grants are an initial least-privilege proposal. Product owners must approve them before production.
2. `IMPEX_ADMIN_ACTOR_IDS` must contain explicit platform-admin user IDs. An authenticated admin session alone does not receive platform-wide grants.
3. This prototype only covers the Mercur permission catalog. BuyerBusiness/RFQ/quote authorization remains a separate IMPEX authorization layer.
4. Mercur allows pending-approval sellers through the generic seller-context middleware so onboarding can continue. The resolver narrows their permission grants, while the suspended/terminated self-profile GET remains intentionally readable to show account status. See `ROUTE_SECURITY_REVIEW.md`; every sellerless route and lifecycle exception still needs integration testing.
5. **This module does not close Mercur's built-in fail-open branch when the resolver is missing or `actor_id` is absent.** In the reviewed upstream middleware, either condition grants the whole catalog and sets `permissions_enforced = false`. The correction must be made in a pinned Mercur fork (or accepted upstream); the diff files are review artifacts only.
6. Do not deploy or merge until the API package builds and tests pass against the pinned Mercur/Medusa versions.
