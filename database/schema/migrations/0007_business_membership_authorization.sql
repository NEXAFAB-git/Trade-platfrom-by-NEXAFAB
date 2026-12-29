-- Backfill every existing business creator as its initial owner.
-- Existing memberships are preserved; the counter remains monotonic per business.
INSERT INTO "impex_buyer_member_counter" ("business_id", "last_number")
SELECT b."id", COALESCE(MAX(NULLIF(substring(m."member_number" from 5), '')::integer), 0)
FROM "impex_buyer_business" b
LEFT JOIN "impex_buyer_membership" m ON m."business_id" = b."id"
GROUP BY b."id"
ON CONFLICT ("business_id") DO UPDATE
SET "last_number" = GREATEST("impex_buyer_member_counter"."last_number", EXCLUDED."last_number");

UPDATE "impex_buyer_membership" m
SET "role" = 'owner', "updated_at" = now()
FROM "impex_buyer_business" b
WHERE m."business_id" = b."id" AND m."actor_id" = b."created_by_actor_id"
  AND m."status" = 'active' AND m."deleted_at" IS NULL;

WITH missing_owners AS (
  SELECT b."id" AS business_id, b."created_by_actor_id" AS actor_id,
         COALESCE(c."last_number", 0) + 1 AS next_number
  FROM "impex_buyer_business" b
  JOIN "impex_user" u ON u."id" = b."created_by_actor_id" AND u."deleted_at" IS NULL
  LEFT JOIN "impex_buyer_member_counter" c ON c."business_id" = b."id"
  WHERE b."deleted_at" IS NULL
    AND NOT EXISTS (
      SELECT 1 FROM "impex_buyer_membership" m
      WHERE m."business_id" = b."id" AND m."actor_id" = b."created_by_actor_id"
        AND m."status" = 'active' AND m."deleted_at" IS NULL
    )
)
INSERT INTO "impex_buyer_membership"
  ("id", "business_id", "actor_id", "role", "status", "member_number")
SELECT gen_random_uuid()::text, business_id, actor_id, 'owner', 'active',
       'MEM-' || lpad(next_number::text, 6, '0')
FROM missing_owners;

UPDATE "impex_buyer_member_counter" c
SET "last_number" = GREATEST(
  c."last_number",
  COALESCE((
    SELECT MAX(substring(m."member_number" from 5)::integer)
    FROM "impex_buyer_membership" m
    WHERE m."business_id" = c."business_id"
  ), 0)
);
