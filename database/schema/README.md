# IMPEX database schema

## Source of truth

The canonical physical database schema is versioned in this directory on
`main`. The logical product/domain model remains documented in
`docs/DOMAIN_MODEL.md`.

The first physical migration is:

- `migrations/0001_buyer_business.ts` — buyer businesses, memberships,
  invitations, their constraints/indexes, and the migration ledger.
- `apply.mjs` — extracts and applies the canonical SQL to exactly one
  PostgreSQL database, records a SHA-256 checksum, and refuses to silently
  rewrite an already-applied migration.

## Environment rule

- `main` owns canonical schema migrations.
- A spike consumes the exact migration source from `main`; it must not
  maintain an independently authored schema.
- Main and spike use physically separate PostgreSQL databases.
- Both databases are migrated using the same runner and exact migration file.
- Production and staging use the same migration history, applied to their own
  database instances.
- Never point CI or a spike at the production connection string.
- Never put database credentials, connection strings or production data in
  this directory or Git.

## Applying the migration

Run once per database, with a separate connection string for each environment:

```powershell
$env:DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/IMPEX_MAIN"
node database/schema/apply.mjs

$env:DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/IMPEX_SPIKE"
node database/schema/apply.mjs
```

The runner uses `psql` from `PATH`; set `PSQL_BIN` if it is installed at a
non-standard location. It executes each migration in one PostgreSQL
transaction. The ledger checksum makes applied migrations immutable: if the
source changes after application, the runner fails instead of pretending the
new source was applied.

## Migration rules

1. Add a new immutable, numbered migration for every schema change.
2. Never edit an applied migration; add a new migration instead.
3. Apply the same canonical migration to each isolated database.
4. Test the exact migration against disposable PostgreSQL before production.
5. Inspect actual PostgreSQL columns, indexes, constraints and foreign keys.
6. Compare the migrated database structures, not just migration filenames.
7. Back up production before applying approved migrations.
8. Do not point CI or a spike at the production connection string.

## Current verification state

The first buyer-business migration is implemented and has been applied to
separate local PostgreSQL 18 databases for `impex_main` and `impex_spike`.
Their schema-only dumps are structurally identical after excluding the
random per-dump PostgreSQL security guard lines. Re-running the migration is
idempotent, and the database CHECK, foreign-key, and partial-unique constraints
were exercised on both databases.

The main-branch `IMPEX Database Schema CI` run passed. The spike CI has also
passed its byte-for-byte migration mirror check and its two-database
PostgreSQL migration/schema-parity steps. The remaining spike CI stages are
the pinned Mercur build and authorization/invitation unit tests. These are
local development databases; no production or Oracle Cloud database has been
migrated or claimed as verified.
