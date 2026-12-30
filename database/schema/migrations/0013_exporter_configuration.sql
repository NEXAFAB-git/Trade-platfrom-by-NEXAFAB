-- Exporter configuration layered onto the existing canonical Supplier profile.
-- Exporters remain Supplier marketplace participants; no duplicate exporter identity.

ALTER TABLE impex_supplier_profile
  ADD COLUMN IF NOT EXISTS export_markets jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS annual_export_volume_band text NULL,
  ADD COLUMN IF NOT EXISTS export_capacity jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS preferred_trade_terms jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS export_readiness_status text NOT NULL DEFAULT 'not_configured'
    CHECK (export_readiness_status IN ('not_configured','in_progress','ready','needs_review')),
  ADD CONSTRAINT impex_supplier_export_markets_array
    CHECK (jsonb_typeof(export_markets)='array'),
  ADD CONSTRAINT impex_supplier_export_capacity_array
    CHECK (jsonb_typeof(export_capacity)='array'),
  ADD CONSTRAINT impex_supplier_export_trade_terms_array
    CHECK (jsonb_typeof(preferred_trade_terms)='array');

CREATE INDEX IF NOT EXISTS idx_impex_exporter_marketplace_markets
  ON impex_supplier_profile USING gin(export_markets)
  WHERE supplier_type='exporter';

CREATE TABLE IF NOT EXISTS impex_exporter_credential (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  credential_type text NOT NULL CHECK (credential_type IN
    ('export_license','trade_registration','certificate','quality_certification','other')),
  name text NOT NULL,
  credential_number text NULL,
  issuing_authority text NULL,
  issuing_country char(2) NOT NULL,
  valid_from date NULL,
  valid_until date NULL,
  evidence_url text NULL,
  evidence_storage_key text NULL UNIQUE,
  evidence_filename text NULL,
  evidence_content_type text NULL CHECK (evidence_content_type IS NULL OR evidence_content_type IN ('application/pdf','image/jpeg','image/png')),
  evidence_byte_size bigint NULL CHECK (evidence_byte_size IS NULL OR (evidence_byte_size > 0 AND evidence_byte_size <= 10485760)),
  evidence_sha256 text NULL,
  verification_status text NOT NULL DEFAULT 'declared'
    CHECK (verification_status IN ('declared','pending_review','verified','rejected','expired')),
  verification_note text NULL,
  deleted_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (length(btrim(name))>0),
  CHECK (valid_from IS NULL OR valid_until IS NULL OR valid_until>=valid_from),
  CHECK (evidence_url IS NULL OR evidence_url ~* '^https://')
);
CREATE INDEX IF NOT EXISTS idx_impex_exporter_credential_business
  ON impex_exporter_credential(business_id,verification_status,credential_type,valid_until)\n  WHERE deleted_at IS NULL;
