-- Company profile and manual verification workflow.
-- Reviewer grants are provisioned out-of-band by a database administrator;
-- no applicant-facing endpoint can grant platform reviewer authority.

ALTER TABLE impex_buyer_business
  ADD COLUMN IF NOT EXISTS registration_number text,
  ADD COLUMN IF NOT EXISTS tax_identifier text,
  ADD COLUMN IF NOT EXISTS business_type text,
  ADD COLUMN IF NOT EXISTS address_line1 text,
  ADD COLUMN IF NOT EXISTS address_line2 text,
  ADD COLUMN IF NOT EXISTS city text,
  ADD COLUMN IF NOT EXISTS postal_code text,
  ADD COLUMN IF NOT EXISTS website text,
  ADD COLUMN IF NOT EXISTS contact_phone text,
  ADD COLUMN IF NOT EXISTS verification_status text NOT NULL DEFAULT 'not_submitted',
  ADD COLUMN IF NOT EXISTS verification_submitted_at timestamptz,
  ADD COLUMN IF NOT EXISTS verification_reviewed_at timestamptz,
  ADD COLUMN IF NOT EXISTS verification_reviewer_id text REFERENCES impex_user(id) ON DELETE RESTRICT,
  ADD COLUMN IF NOT EXISTS verification_decision_note text;

ALTER TABLE impex_buyer_business
  DROP CONSTRAINT IF EXISTS impex_buyer_business_verification_status_check;
ALTER TABLE impex_buyer_business
  ADD CONSTRAINT impex_buyer_business_verification_status_check
  CHECK (verification_status IN
    ('not_submitted','submitted','in_review','needs_information','approved','rejected'));

CREATE INDEX IF NOT EXISTS idx_impex_business_verification_queue
  ON impex_buyer_business (verification_status, verification_submitted_at)
  WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS impex_platform_reviewer (
  user_id text PRIMARY KEY REFERENCES impex_user(id) ON DELETE RESTRICT,
  role text NOT NULL CHECK (role IN ('reviewer','senior_reviewer')),
  granted_by_user_id text NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  granted_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz NULL,
  CHECK (granted_by_user_id IS NULL OR granted_by_user_id <> user_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_platform_reviewer_active
  ON impex_platform_reviewer(user_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS impex_business_document (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  uploaded_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  document_type text NOT NULL CHECK (document_type IN
    ('registration_certificate','tax_certificate','proof_of_address','identity_document','other')),
  original_filename text NOT NULL,
  content_type text NOT NULL CHECK (content_type IN ('application/pdf','image/jpeg','image/png')),
  byte_size bigint NOT NULL CHECK (byte_size > 0 AND byte_size <= 10485760),
  sha256 text NOT NULL,
  storage_key text NOT NULL UNIQUE,
  review_status text NOT NULL DEFAULT 'pending'
    CHECK (review_status IN ('pending','accepted','rejected')),
  reviewer_note text NULL,
  reviewed_by_user_id text NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  reviewed_at timestamptz NULL,
  uploaded_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz NULL
);
CREATE INDEX IF NOT EXISTS idx_impex_business_document_business
  ON impex_business_document(business_id, uploaded_at DESC)
  WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_impex_business_document_review
  ON impex_business_document(review_status, uploaded_at)
  WHERE deleted_at IS NULL;
