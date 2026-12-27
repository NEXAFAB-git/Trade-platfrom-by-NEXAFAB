import { Migration } from "@medusajs/framework/mikro-orm/migrations"

/**
 * Initial PostgreSQL schema for IMPEX buyer businesses, memberships,
 * and email invitations. Keep in sync with the Medusa model definitions.
 *
 * This migration is versioned with the API code. It is not applied to any
 * database until `medusa db:migrate` is run against the intended DATABASE_URL.
 */
export class Migration20261227090000 extends Migration {
  override async up(): Promise<void> {
    this.addSql(`
      create table if not exists "impex_buyer_business" (
        "id" text not null,
        "name" text not null,
        "legal_name" text null,
        "country_code" text not null,
        "status" text not null default 'pending',
        "created_by_actor_id" text not null,
        "created_at" timestamptz not null default now(),
        "updated_at" timestamptz not null default now(),
        "deleted_at" timestamptz null,
        constraint "impex_buyer_business_pkey" primary key ("id"),
        constraint "impex_buyer_business_status_check"
          check ("status" in ('pending', 'active', 'suspended'))
      );

      create index if not exists "IDX_impex_buyer_business_status"
        on "impex_buyer_business" ("status")
        where "deleted_at" is null;

      create table if not exists "impex_buyer_membership" (
        "id" text not null,
        "business_id" text not null,
        "actor_id" text not null,
        "role" text not null,
        "status" text not null default 'active',
        "created_at" timestamptz not null default now(),
        "updated_at" timestamptz not null default now(),
        "deleted_at" timestamptz null,
        constraint "impex_buyer_membership_pkey" primary key ("id"),
        constraint "impex_buyer_membership_role_check"
          check ("role" in ('owner', 'procurement_manager', 'buyer', 'finance', 'viewer')),
        constraint "impex_buyer_membership_status_check"
          check ("status" in ('active', 'revoked'))
      );

      create index if not exists "IDX_impex_buyer_membership_actor_business"
        on "impex_buyer_membership" ("actor_id", "business_id")
        where "deleted_at" is null;

      create unique index if not exists "IDX_impex_buyer_membership_active_unique"
        on "impex_buyer_membership" ("business_id", "actor_id")
        where "status" = 'active' and "deleted_at" is null;

      create table if not exists "impex_buyer_invitation" (
        "id" text not null,
        "business_id" text not null,
        "email" text not null,
        "role" text not null,
        "token_hash" text not null,
        "status" text not null default 'pending',
        "expires_at" timestamptz not null,
        "accepted_by_actor_id" text null,
        "accepted_at" timestamptz null,
        "revoked_at" timestamptz null,
        "created_by_actor_id" text not null,
        "created_at" timestamptz not null default now(),
        "updated_at" timestamptz not null default now(),
        "deleted_at" timestamptz null,
        constraint "impex_buyer_invitation_pkey" primary key ("id"),
        constraint "impex_buyer_invitation_role_check"
          check ("role" in ('procurement_manager', 'buyer', 'finance', 'viewer')),
        constraint "impex_buyer_invitation_status_check"
          check ("status" in ('pending', 'accepted', 'revoked')),
        constraint "impex_buyer_invitation_token_hash_unique" unique ("token_hash")
      );

      create index if not exists "IDX_impex_buyer_invitation_business_status"
        on "impex_buyer_invitation" ("business_id", "status")
        where "deleted_at" is null;

      create index if not exists "IDX_impex_buyer_invitation_email"
        on "impex_buyer_invitation" ("email")
        where "deleted_at" is null;
    `)
  }

  override async down(): Promise<void> {
    this.addSql(`
      drop table if exists "impex_buyer_invitation" cascade;
      drop table if exists "impex_buyer_membership" cascade;
      drop table if exists "impex_buyer_business" cascade;
    `)
  }
}
