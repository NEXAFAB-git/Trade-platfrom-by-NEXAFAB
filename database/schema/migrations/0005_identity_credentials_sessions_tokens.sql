-- IMPEX identity persistence. Secrets are represented only by one-way hashes.
-- Application code must rotate/invalidate tokens transactionally and never log raw values.

CREATE TABLE IF NOT EXISTS "impex_user_credentials" (
  "user_id" text PRIMARY KEY REFERENCES "impex_user" ("id") ON DELETE RESTRICT,
  "password_hash" text NOT NULL,
  "password_changed_at" timestamptz NOT NULL DEFAULT now(),
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "updated_at" timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS "impex_auth_session" (
  "id" text PRIMARY KEY,
  "user_id" text NOT NULL REFERENCES "impex_user" ("id") ON DELETE RESTRICT,
  "token_hash" text NOT NULL UNIQUE,
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "last_seen_at" timestamptz NOT NULL DEFAULT now(),
  "expires_at" timestamptz NOT NULL,
  "revoked_at" timestamptz NULL,
  "user_agent" text NULL,
  "ip_address" inet NULL,
  CHECK ("expires_at" > "created_at")
);

CREATE INDEX IF NOT EXISTS "IDX_impex_auth_session_user_active"
  ON "impex_auth_session" ("user_id", "expires_at")
  WHERE "revoked_at" IS NULL;

CREATE TABLE IF NOT EXISTS "impex_auth_token" (
  "id" text PRIMARY KEY,
  "user_id" text NOT NULL REFERENCES "impex_user" ("id") ON DELETE RESTRICT,
  "purpose" text NOT NULL
    CHECK ("purpose" IN ('email_verification', 'password_reset')),
  "token_hash" text NOT NULL UNIQUE,
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "expires_at" timestamptz NOT NULL,
  "consumed_at" timestamptz NULL,
  "invalidated_at" timestamptz NULL,
  CHECK ("expires_at" > "created_at"),
  CHECK ("consumed_at" IS NULL OR "invalidated_at" IS NULL)
);

CREATE INDEX IF NOT EXISTS "IDX_impex_auth_token_user_purpose"
  ON "impex_auth_token" ("user_id", "purpose", "expires_at")
  WHERE "consumed_at" IS NULL AND "invalidated_at" IS NULL;

CREATE TABLE IF NOT EXISTS "impex_audit_event" (
  "id" text PRIMARY KEY,
  "actor_user_id" text NULL REFERENCES "impex_user" ("id") ON DELETE RESTRICT,
  "business_id" text NULL REFERENCES "impex_buyer_business" ("id") ON DELETE RESTRICT,
  "action" text NOT NULL,
  "target_type" text NOT NULL,
  "target_id" text NULL,
  "occurred_at" timestamptz NOT NULL DEFAULT now(),
  "ip_address" inet NULL,
  "metadata" jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS "IDX_impex_audit_event_actor_time"
  ON "impex_audit_event" ("actor_user_id", "occurred_at" DESC);
CREATE INDEX IF NOT EXISTS "IDX_impex_audit_event_business_time"
  ON "impex_audit_event" ("business_id", "occurred_at" DESC);

-- Enforce case-insensitive uniqueness for future registrations. If historical
-- duplicates exist, migration intentionally fails so they can be reconciled.
CREATE UNIQUE INDEX IF NOT EXISTS "IDX_impex_user_email_ci_unique"
  ON "impex_user" (lower("email"))
  WHERE "deleted_at" IS NULL;
