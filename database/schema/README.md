# IMPEX database schema

## Source of truth

The canonical physical database schema is versioned in this directory on
`main`. The logical product/domain model remains documented in
`docs/DOMAIN_MODEL.md`.

The first physical migration is:

- `migrations/0001_buyer_business.ts` — buyer businesses, memberships and
  invitations, including their constraints, foreign keys and indexes.

The migration is intentionally a first foundation slice, not the complete
IMPEX schema. Marketplace, RFQ/order, trade intelligence, landed-cost and
shipment tables must be added as later migrations after their contracts are
approved.

## Environment rule

- `main` owns canonical schema migrations.
- A spike must consume the exact migration source from `main`.
- Spike/CI databases are isolated PostgreSQL databases created from the same
  canonical migrations.
- Production and staging use the same migration history, applied to their
  own database instances.
- Never use a spike-specific schema definition as the production authority.
- Never put database credentials, connection strings or production data in
  this directory or Git.

## Migration rules

1. Add a new immutable, numbered migration for every schema change.
2. Do not edit a migration after it has been applied in a shared environment.
3. Test the exact migration against disposable PostgreSQL before production.
4. Inspect actual PostgreSQL columns, indexes, constraints and foreign keys.
5. Compare the migrated database with the canonical migration and ORM models.
6. Back up production before applying approved migrations.
7. Do not point CI or a spike at the production connection string.

## Current verification state

The canonical first migration is committed as the intended schema contract.
It is **not yet runtime-validated**. The API spike must import this exact file,
build successfully, apply it to an isolated PostgreSQL database, and print
actual schema metadata before this migration is considered verified.
