# IMPEX PostgreSQL schema

The canonical IMPEX schema is defined by the ordered SQL migrations in this directory. Python backend services must use these migrations; do not maintain a second independently authored schema.

## Database ownership

- IMPEX owns its application database and migration history.
- Saleor owns a separate PostgreSQL database for its commerce engine.
- Do not share tables, ORM models or database ownership between IMPEX and Saleor.
- Main and spike environments use separate physical IMPEX databases with the exact same migration files and runner.
- Saleor's local development database is separate from both IMPEX databases.
- Never point CI or a spike at production.

## Applying migrations

Set DATABASE_URL to exactly one IMPEX database and run:

    python database/schema/apply.py

The runner uses psql from PATH. Set PSQL_BIN if needed. It applies ordered .sql files, records SHA-256 checksums in impex_schema_migrations, skips migrations whose checksums match, and refuses to silently rewrite an applied migration.

## Migration rules

1. Add a new, monotonically numbered SQL migration for every schema change.
2. Never edit an applied migration; add a forward-only migration.
3. Apply the exact same migration files to main, spike, staging and production databases.
4. Test every migration against disposable PostgreSQL before production.
5. Inspect actual columns, indexes, constraints and foreign keys.
6. Compare actual schema structures between main and spike, not only filenames.
7. Keep credentials and production data out of Git.
8. Review production migration and restore procedures before deployment.

## Current migrations

- 0001_buyer_business.sql — buyer businesses, memberships, invitations and migration ledger.
- 0002_impex_user_auth.sql — IMPEX user identity profile.
- 0003_buyer_member_numbers.sql — business-scoped member numbers and concurrent allocation counter.

The SQL preserves the existing canonical table names, columns, indexes and constraints while removing TypeScript from the backend schema toolchain.
