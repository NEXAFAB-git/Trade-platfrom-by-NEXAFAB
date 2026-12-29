-- Product catalog normalization and supplier marketplace governance.
-- IMPEX remains authoritative for trade identity and supplier publication.
-- Saleor IDs are optional until an explicitly approved commerce sync exists.

CREATE TABLE IF NOT EXISTS impex_product_category (
  id text PRIMARY KEY,
  parent_id text NULL REFERENCES impex_product_category(id) ON DELETE RESTRICT,
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  description text NULL,
  is_active boolean NOT NULL DEFAULT true,
  sort_order integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE INDEX IF NOT EXISTS idx_impex_product_category_parent
  ON impex_product_category(parent_id, sort_order, name) WHERE is_active;

CREATE TABLE IF NOT EXISTS impex_hs_code (
  id text PRIMARY KEY,
  nomenclature text NOT NULL DEFAULT 'HS',
  nomenclature_version text NOT NULL,
  code text NOT NULL,
  description text NOT NULL,
  jurisdiction_country char(2) NULL,
  parent_id text NULL REFERENCES impex_hs_code(id) ON DELETE RESTRICT,
  is_active boolean NOT NULL DEFAULT true,
  source_name text NULL,
  source_url text NULL,
  effective_from date NULL,
  effective_until date NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (nomenclature, nomenclature_version, code, jurisdiction_country),
  CHECK (effective_from IS NULL OR effective_until IS NULL OR effective_until >= effective_from)
);
CREATE INDEX IF NOT EXISTS idx_impex_hs_code_lookup
  ON impex_hs_code(nomenclature, nomenclature_version, code);
CREATE INDEX IF NOT EXISTS idx_impex_hs_code_jurisdiction
  ON impex_hs_code(jurisdiction_country, code) WHERE is_active;

ALTER TABLE impex_product
  ADD COLUMN IF NOT EXISTS category_id text NULL REFERENCES impex_product_category(id) ON DELETE RESTRICT,
  ADD COLUMN IF NOT EXISTS hs_code_id text NULL REFERENCES impex_hs_code(id) ON DELETE RESTRICT,
  ADD COLUMN IF NOT EXISTS attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true,
  ADD COLUMN IF NOT EXISTS created_by_business_id text NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS idx_impex_product_category_active
  ON impex_product(category_id, name) WHERE is_active;
CREATE INDEX IF NOT EXISTS idx_impex_product_hs_code
  ON impex_product(hs_code_id) WHERE hs_code_id IS NOT NULL;

-- Keep legacy text fields readable during migration; normalized references are canonical.
UPDATE impex_product SET category = NULL WHERE category IS NOT NULL AND btrim(category) = '';
UPDATE impex_product SET hs_code = NULL WHERE hs_code IS NOT NULL AND btrim(hs_code) = '';

ALTER TABLE impex_supplier_listing
  DROP CONSTRAINT IF EXISTS impex_supplier_listing_status_check;
ALTER TABLE impex_supplier_listing
  ADD CONSTRAINT impex_supplier_listing_status_check
  CHECK (status IN ('draft','published','paused','removed','active','inactive','suspended'));
ALTER TABLE impex_supplier_listing
  ALTER COLUMN saleor_variant_id DROP NOT NULL,
  ALTER COLUMN saleor_warehouse_id DROP NOT NULL,
  ADD COLUMN IF NOT EXISTS title text NULL,
  ADD COLUMN IF NOT EXISTS description text NULL,
  ADD COLUMN IF NOT EXISTS manufacturer_name text NULL,
  ADD COLUMN IF NOT EXISTS is_manufacturer boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS updated_by_user_id text NULL REFERENCES impex_user(id) ON DELETE RESTRICT;

-- Existing active listings are not silently made public. They require explicit supplier publication.
UPDATE impex_supplier_listing SET status='draft' WHERE status='active';

CREATE TABLE IF NOT EXISTS impex_supplier_profile (
  business_id text PRIMARY KEY REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  public_name text NULL,
  description text NULL,
  supplier_type text NOT NULL DEFAULT 'trader'
    CHECK (supplier_type IN ('manufacturer','trader','distributor',' exporter','service_provider')),
  website text NULL,
  contact_email text NULL,
  contact_phone text NULL,
  address_line1 text NULL,
  city text NULL,
  region text NULL,
  postal_code text NULL,
  country_code char(2) NOT NULL,
  capabilities jsonb NOT NULL DEFAULT '[]'::jsonb,
  certifications jsonb NOT NULL DEFAULT '[]'::jsonb,
  publication_status text NOT NULL DEFAULT 'draft'
    CHECK (publication_status IN ('draft','published','suspended')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_profile_discovery
  ON impex_supplier_profile(country_code, supplier_type, business_id)
  WHERE publication_status='published';

ALTER TABLE impex_supplier_listing
  ADD COLUMN IF NOT EXISTS publication_status text NOT NULL DEFAULT 'draft'
    CHECK (publication_status IN ('draft','published','paused','removed'));

CREATE INDEX IF NOT EXISTS idx_impex_supplier_listing_public
  ON impex_supplier_listing(product_id, supplier_business_id)
  WHERE publication_status='published' AND status NOT IN ('suspended','removed','inactive');

CREATE INDEX IF NOT EXISTS idx_impex_offer_price_public
  ON impex_offer_price(supplier_listing_id, valid_from, valid_until)
  WHERE source_status IN ('declared','verified');

