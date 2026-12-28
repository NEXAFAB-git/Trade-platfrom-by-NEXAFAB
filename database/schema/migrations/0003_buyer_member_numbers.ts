/** Forward-only member-number migration. Numbers are unique within each business. */
export const IMPEX_BUYER_MEMBER_NUMBER_UP_SQL = String.raw`ALTER TABLE "impex_buyer_membership"
  ADD COLUMN IF NOT EXISTS "member_number" text;

CREATE TABLE IF NOT EXISTS "impex_buyer_member_counter" (
  "business_id" text PRIMARY KEY REFERENCES "impex_buyer_business" ("id") ON DELETE RESTRICT,
  "last_number" integer NOT NULL DEFAULT 0 CHECK ("last_number" >= 0)
);

WITH ranked AS (
  SELECT "id", "business_id",
    row_number() OVER (PARTITION BY "business_id" ORDER BY "created_at", "id") AS rn
  FROM "impex_buyer_membership"
  WHERE "member_number" IS NULL
)
UPDATE "impex_buyer_membership" m
SET "member_number" = 'MEM-' || lpad(r.rn::text, 6, '0')
FROM ranked r
WHERE m."id" = r."id";

INSERT INTO "impex_buyer_member_counter" ("business_id", "last_number")
SELECT "business_id", max(substring("member_number" from 5)::integer)
FROM "impex_buyer_membership"
GROUP BY "business_id"
ON CONFLICT ("business_id") DO UPDATE
SET "last_number" = GREATEST(
  "impex_buyer_member_counter"."last_number",
  EXCLUDED."last_number"
);

ALTER TABLE "impex_buyer_membership"
  ALTER COLUMN "member_number" SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS "IDX_impex_buyer_membership_business_member_number"
  ON "impex_buyer_membership" ("business_id", "member_number")
  WHERE "deleted_at" IS NULL;`;

export const IMPEX_BUYER_MEMBER_NUMBER_DOWN_SQL = String.raw`DROP INDEX IF EXISTS "IDX_impex_buyer_membership_business_member_number";
ALTER TABLE "impex_buyer_membership" DROP COLUMN IF EXISTS "member_number";
DROP TABLE IF EXISTS "impex_buyer_member_counter";`;
