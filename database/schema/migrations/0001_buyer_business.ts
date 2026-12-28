/**
 * IMPEX canonical physical schema migration.
 *
 * This file on main is the single source of truth for the initial
 * buyer-business foundation. The spike CI and runtime migration runner
 * consume this exact SQL; do not maintain a separate schema definition.
 *
 * Add later schema changes as new immutable, forward-only migration files.
 * Never edit an already-applied migration; add a new migration instead.
 */

export const IMPEX_BUYER_BUSINESS_UP_SQL = String.raw`CREATE TABLE IF NOT EXISTS "impex_schema_migrations" (
  "version" text PRIMARY KEY,
  "checksum" text NOT NULL,
  "applied_at" timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS "impex_buyer_business" (
  "id" text PRIMARY KEY,
  "name" text NOT NULL,
  "legal_name" text NULL,
  "country_code" text NOT NULL,
  "status" text NOT NULL DEFAULT 'pending'
    CHECK ("status" IN ('pending', 'active', 'suspended')),
  "created_by_actor_id" text NOT NULL,
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "updated_at" timestamptz NOT NULL DEFAULT now(),
  "deleted_at" timestamptz NULL
);

CREATE TABLE IF NOT EXISTS "impex_buyer_membership" (
  "id" text PRIMARY KEY,
  "business_id" text NOT NULL REFERENCES "impex_buyer_business" ("id") ON DELETE RESTRICT,
  "actor_id" text NOT NULL,
  "role" text NOT NULL
    CHECK ("role" IN ('owner', 'procurement_manager', 'buyer', 'finance', 'viewer')),
  "status" text NOT NULL DEFAULT 'active'
    CHECK ("status" IN ('active', 'revoked')),
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "updated_at" timestamptz NOT NULL DEFAULT now(),
  "deleted_at" timestamptz NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS "IDX_impex_buyer_membership_active_unique"
  ON "impex_buyer_membership" ("business_id", "actor_id")
  WHERE "status" = 'active';

CREATE INDEX IF NOT EXISTS "IDX_impex_buyer_membership_actor_business"
  ON "impex_buyer_membership" ("actor_id", "business_id");

CREATE TABLE IF NOT EXISTS "impex_buyer_invitation" (
  "id" text PRIMARY KEY,
  "business_id" text NOT NULL REFERENCES "impex_buyer_business" ("id") ON DELETE RESTRICT,
  "email" text NOT NULL,
  "role" text NOT NULL
    CHECK ("role" IN ('procurement_manager', 'buyer', 'finance', 'viewer')),
  "token_hash" text NOT NULL UNIQUE,
  "status" text NOT NULL DEFAULT 'pending'
    CHECK ("status" IN ('pending', 'accepted', 'revoked')),
  "expires_at" timestamptz NOT NULL,
  "accepted_by_actor_id" text NULL,
  "accepted_at" timestamptz NULL,
  "revoked_at" timestamptz NULL,
  "created_by_actor_id" text NOT NULL,
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "updated_at" timestamptz NOT NULL DEFAULT now(),
  "deleted_at" timestamptz NULL
);

CREATE INDEX IF NOT EXISTS "IDX_impex_buyer_invitation_business_status"
  ON "impex_buyer_invitation" ("business_id", "status");

CREATE INDEX IF NOT EXISTS "IDX_impex_buyer_invitation_email"
  ON "impex_buyer_invitation" ("email");`;

export const IMPEX_BUYER_BUSINESS_DOWN_SQL = String.raw`DROP TABLE IF EXISTS "impex_buyer_invitation";
DROP TABLE IF EXISTS "impex_buyer_membership";
DROP TABLE IF EXISTS "impex_buyer_business";
DROP TABLE IF EXISTS "impex_schema_migrations";`;
