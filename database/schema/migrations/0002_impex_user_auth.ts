/**
 * IMPEX buyer identity foundation.
 * Password credentials and verification tokens are owned by Medusa Auth;
 * this table stores the IMPEX User domain record only.
 */
export const IMPEX_USER_AUTH_UP_SQL = String.raw`CREATE TABLE IF NOT EXISTS "impex_user" (
  "id" text PRIMARY KEY,
  "email" text NOT NULL,
  "first_name" text NULL,
  "last_name" text NULL,
  "status" text NOT NULL DEFAULT 'pending'
    CHECK ("status" IN ('pending', 'active', 'suspended')),
  "email_verified_at" timestamptz NULL,
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "updated_at" timestamptz NOT NULL DEFAULT now(),
  "deleted_at" timestamptz NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS "IDX_impex_user_email_unique"
  ON "impex_user" ("email")
  WHERE "deleted_at" IS NULL;`

/**
 * This migration owns account identity records. A destructive down migration
 * would delete user profiles while leaving Medusa auth identities behind.
 * Refuse rollback after deployment; use a reviewed forward migration instead.
 */
export const IMPEX_USER_AUTH_DOWN_SQL = String.raw`DO $impex$
BEGIN
  RAISE EXCEPTION 'IMPEX user-auth migration is irreversible: dropping impex_user would orphan Medusa auth identities and delete account data';
END
$impex$;`
