-- Business invitation lifecycle: explicit expiry state and one pending invitation
-- per business/email. Expiry is materialized by the application under a business
-- row lock so the partial unique index remains deterministic and race-safe.

UPDATE impex_buyer_invitation
SET status = 'expired', updated_at = now()
WHERE status = 'pending' AND expires_at <= now();

WITH ranked AS (
  SELECT id,
         row_number() OVER (
           PARTITION BY business_id, lower(email)
           ORDER BY created_at, id
         ) AS position
  FROM impex_buyer_invitation
  WHERE status = 'pending' AND deleted_at IS NULL
)
UPDATE impex_buyer_invitation invitation
SET status = 'expired', updated_at = now()
FROM ranked
WHERE invitation.id = ranked.id AND ranked.position > 1;

ALTER TABLE impex_buyer_invitation
  DROP CONSTRAINT IF EXISTS impex_buyer_invitation_status_check;

ALTER TABLE impex_buyer_invitation
  ADD CONSTRAINT impex_buyer_invitation_status_check
  CHECK (status IN ('pending', 'accepted', 'revoked', 'expired'));

CREATE UNIQUE INDEX IF NOT EXISTS IDX_impex_buyer_invitation_pending_unique
  ON impex_buyer_invitation (business_id, lower(email))
  WHERE status = 'pending' AND deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS IDX_impex_buyer_invitation_token_status_expiry
  ON impex_buyer_invitation (token_hash, status, expires_at)
  WHERE deleted_at IS NULL;
