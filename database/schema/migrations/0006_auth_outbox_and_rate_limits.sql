-- Durable encrypted email delivery and database-backed authentication throttling.
-- The outbox stores encrypted payloads because verification/reset links contain
-- one-time secrets. The encryption key is supplied only through runtime config.

CREATE TABLE IF NOT EXISTS "impex_email_outbox" (
  "id" text PRIMARY KEY,
  "recipient" text NOT NULL,
  "payload_ciphertext" bytea NOT NULL,
  "status" text NOT NULL DEFAULT 'pending'
    CHECK ("status" IN ('pending', 'processing', 'sent', 'failed')),
  "attempt_count" integer NOT NULL DEFAULT 0 CHECK ("attempt_count" >= 0),
  "next_attempt_at" timestamptz NOT NULL DEFAULT now(),
  "locked_at" timestamptz NULL,
  "sent_at" timestamptz NULL,
  "last_error" text NULL,
  "created_at" timestamptz NOT NULL DEFAULT now(),
  "updated_at" timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS "IDX_impex_email_outbox_pending"
  ON "impex_email_outbox" ("next_attempt_at", "created_at")
  WHERE "status" IN ('pending', 'processing');

CREATE TABLE IF NOT EXISTS "impex_auth_rate_limit" (
  "key_hash" char(64) PRIMARY KEY,
  "window_started_at" timestamptz NOT NULL DEFAULT now(),
  "attempts" integer NOT NULL DEFAULT 0 CHECK ("attempts" >= 0),
  "blocked_until" timestamptz NULL,
  "updated_at" timestamptz NOT NULL DEFAULT now()
);
