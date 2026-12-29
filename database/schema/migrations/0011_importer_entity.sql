-- Importer entity foundation. Existing Business identity remains canonical.
CREATE TABLE IF NOT EXISTS impex_business_trade_role (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  role text NOT NULL CHECK (role IN ('importer','supplier')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive','suspended')),
  activated_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (business_id, role)
);
CREATE INDEX IF NOT EXISTS idx_impex_business_trade_role_role_status
  ON impex_business_trade_role(role, status, business_id);

CREATE TABLE IF NOT EXISTS impex_importer_profile (
  business_id text PRIMARY KEY REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  importer_type text NOT NULL DEFAULT 'trading_company'
    CHECK (importer_type IN ('manufacturer','wholesaler','retailer','distributor','trading_company','other')),
  importing_countries jsonb NOT NULL DEFAULT '[]'::jsonb,
  destination_markets jsonb NOT NULL DEFAULT '[]'::jsonb,
  preferred_origins jsonb NOT NULL DEFAULT '[]'::jsonb,
  product_categories jsonb NOT NULL DEFAULT '[]'::jsonb,
  annual_import_volume_band text NULL,
  preferred_trade_terms jsonb NOT NULL DEFAULT '[]'::jsonb,
  profile_status text NOT NULL DEFAULT 'draft'
    CHECK (profile_status IN ('draft','active','suspended')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (jsonb_typeof(importing_countries) = 'array'),
  CHECK (jsonb_typeof(destination_markets) = 'array'),
  CHECK (jsonb_typeof(preferred_origins) = 'array'),
  CHECK (jsonb_typeof(product_categories) = 'array'),
  CHECK (jsonb_typeof(preferred_trade_terms) = 'array')
);

CREATE TABLE IF NOT EXISTS impex_importer_sourcing_requirement (
  id text PRIMARY KEY,
  importer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  product_id text NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  hs_code_id text NULL REFERENCES impex_hs_code(id) ON DELETE RESTRICT,
  product_name text NOT NULL,
  specifications jsonb NOT NULL DEFAULT '{}'::jsonb,
  quantity numeric(18,6) NOT NULL CHECK (quantity > 0),
  unit text NOT NULL,
  target_unit_price numeric(18,6) NULL CHECK (target_unit_price IS NULL OR target_unit_price >= 0),
  target_currency char(3) NULL,
  origin_countries jsonb NOT NULL DEFAULT '[]'::jsonb,
  destination_country char(2) NOT NULL,
  required_certifications jsonb NOT NULL DEFAULT '[]'::jsonb,
  target_delivery_date date NULL,
  status text NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','active','paused','closed','cancelled')),
  visibility text NOT NULL DEFAULT 'private'
    CHECK (visibility IN ('private','shared')),
  created_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (target_unit_price IS NULL OR target_currency IS NOT NULL),
  CHECK (jsonb_typeof(specifications) = 'object'),
  CHECK (jsonb_typeof(origin_countries) = 'array'),
  CHECK (jsonb_typeof(required_certifications) = 'array')
);
CREATE INDEX IF NOT EXISTS idx_impex_importer_requirement_business_status
  ON impex_importer_sourcing_requirement(importer_business_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_impex_importer_requirement_product
  ON impex_importer_sourcing_requirement(product_id, hs_code_id)
  WHERE status IN ('active','paused');
CREATE INDEX IF NOT EXISTS idx_impex_importer_requirement_shared
  ON impex_importer_sourcing_requirement(destination_country, status, created_at DESC)
  WHERE visibility='shared' AND status='active';

-- Preserve the business-level supplier capability for every existing supplier profile.
INSERT INTO impex_business_trade_role (id,business_id,role,status)
SELECT gen_random_uuid()::text, business_id, 'supplier', 'active'
FROM impex_supplier_profile
ON CONFLICT (business_id,role) DO NOTHING;
