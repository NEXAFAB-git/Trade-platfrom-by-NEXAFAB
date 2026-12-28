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


## Buyer identity authentication

The IMPEX buyer identity is the `User` domain entity, implemented by the `impex_user` table and Medusa actor type. Medusa Auth's EmailPass provider owns password hashing and auth credentials. Only email/password is enabled for this actor; email verification is required before login. The verification and password-reset subscribers send links through Resend using `RESEND_API_KEY` and `IMPEX_APP_URL`.

Registration flow:
1. `POST /auth/impex_user/emailpass/register` with email and password.
2. Use the returned bearer token to call `POST /impex/users` with profile fields and the same email. The API resolves the email from the authenticated EmailPass identity before creating the User record.
3. Request email verification using Medusa's `POST /auth/verification/request` endpoint and confirm through `POST /auth/verification/confirm`.
4. Login through `POST /auth/impex_user/emailpass`; the configured verification policy blocks unverified accounts.
5. Read the profile through `GET /impex/users/me`.

Password recovery uses Medusa's `POST /auth/impex_user/emailpass/reset-password` and `POST /auth/impex_user/emailpass/update` flows. See `docs/IMPEX_AUTH_FOUNDATION.md`.

Generate the User module migration with `npm run db:generate:user` and review it against the canonical migration at `database/schema/migrations/0002_impex_user_auth.ts` before applying it.
