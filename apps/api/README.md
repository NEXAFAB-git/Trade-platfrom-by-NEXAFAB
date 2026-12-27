# IMPEX Medusa API

This is the initial backend application scaffold for IMPEX, pinned to the reviewed Mercur 2.5.1 / Medusa 2.23.2 compatibility set.

## Local setup

1. Use Node.js 22.23.4+ and npm.
2. Create a dedicated PostgreSQL database named `impex` and a Redis instance.
3. Copy `.env.example` to `.env`, then set real local connection strings and strong independent JWT/cookie secrets.
4. From this directory run `npm install`.
5. Generate module migrations with `npm run db:generate`.
6. Review the generated migration against the checked-in initial migration under `src/modules/buyer-business/migrations`.
7. Run `npm run db:migrate` against the dedicated IMPEX database.
8. Run `npm run dev`.

## Registered modules and infrastructure

- Mercur marketplace layer via `withMercur`.
- Mercur RBAC feature flag enabled.
- IMPEX seller permission resolver registered under the exact `permissions` module key, with the seller module dependency.
- IMPEX buyer-business, membership and invitation module.
- Redis-backed Medusa cache, event bus, workflow engine and locking.
- PostgreSQL is the commerce and IMPEX application database.

## Invitation email secrets

Set `RESEND_API_KEY` and `IMPEX_APP_URL` only in the backend runtime secret manager. The sender is fixed in the server adapter as `IMPEX by NEXAFAB <contact@nexafab.pk>`. Never commit a real API key or put it in frontend-exposed variables.

## Current limitations

This scaffold registers the data modules and the email adapter. It does not yet constitute a production-ready invitation API: HTTP route handlers, verified-email resolution from the authenticated identity provider, delivery webhook verification, outbox/retry processing, and route-level integration tests must be completed before invitations can be enabled for users.

The checked-in SQL migration is an initial, reversible PostgreSQL schema. It has not been applied to a live database. Generate and inspect Medusa's module migration before applying to any environment; do not point this at a production database until the schema and rollback have been reviewed.
