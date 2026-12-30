-- Buyer-private supplier qualification records linked to an importer's sourcing requirement.
-- Supplier identity and public marketplace data remain on the canonical Business/Supplier profile.

CREATE TABLE IF NOT EXISTS impex_supplier_qualification (
  id text PRIMARY KEY,
  importer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  supplier_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  sourcing_requirement_id text NOT NULL REFERENCES impex_importer_sourcing_requirement(id) ON DELETE RESTRICT,
  status text NOT NULL DEFAULT 'shortlisted'
    CHECK (status IN ('shortlisted','contacted','qualified','rejected','archived')),
  notes text NULL,
  fit_score smallint NOT NULL CHECK (fit_score BETWEEN 0 AND 100),
  match_reasons jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(match_reasons)='array'),
  created_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  updated_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (importer_business_id <> supplier_business_id),
  UNIQUE (importer_business_id, sourcing_requirement_id, supplier_business_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_qualification_pipeline
  ON impex_supplier_qualification(importer_business_id, sourcing_requirement_id, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_qualification_supplier
  ON impex_supplier_qualification(supplier_business_id, status, updated_at DESC);
