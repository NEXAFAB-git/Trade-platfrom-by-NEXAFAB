# Register IMPEX modules in the Mercur POC

This is the integration fragment for the pinned Mercur basic template. Copy the two module directories into the template API's `src/modules` directory before applying the configuration.

## Required feature flag and module declarations

Merge these entries into the existing `withMercur({...})` configuration. Preserve Mercur's existing modules; do not replace its Redis event bus, workflow engine, cache, or locking providers.

```ts
featureFlags: {
  seller_registration: true,
  rbac: true,
},

modules: [
  // Keep the existing Mercur/Medusa module declarations.
  {
    resolve: "./src/modules/permissions",
    dependencies: ["seller"],
    options: {
      admin_actor_ids: (process.env.IMPEX_ADMIN_ACTOR_IDS ?? "")
        .split(",")
        .map((value) => value.trim())
        .filter(Boolean),
    },
  },
  {
    resolve: "./src/modules/buyer-business",
  },
],
```

## Required source layout

- `src/modules/permissions`: IMPEX seller permission resolver and role policy.
- `src/modules/buyer-business`: buyer business and membership models, service, and access policy.

The permissions module must be registered under the exact key `permissions`, because Mercur's middleware resolves that module by name. The seller module dependency is required for supported server-side membership lookups.

## Security notes

- Set `IMPEX_ADMIN_ACTOR_IDS` to explicit immutable actor IDs only. Never derive platform administrator status from an email domain, request body, or generic authenticated-admin role.
- Keep `rbac: true`; without it, Mercur's role-based permission behavior is not enabled.
- The source fork's fail-closed middleware patch is still required. Registering the resolver does not fix Mercur's missing-actor fail-open branch.
- Keep sellerless registration, selection, and invitation routes under their own route-specific authorization checks.
- Do not expose generated buyer-business CRUD routes. Build explicit routes/workflows with server-side actor and business-context resolution.

## Validation status

The seller permission resolver and tests passed the earlier seller-only CI run against the pinned Mercur workspace. The buyer-business module has been added to the same CI workflow; its latest run is pending at the time of this update. Neither result proves a fully bootstrapped Mercur app. PostgreSQL migrations, route-level integration tests, and end-to-end buyer/supplier workflows remain outstanding.
