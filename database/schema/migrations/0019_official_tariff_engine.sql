-- Official, versioned tariff-line reference data with ad-valorem and weight-based duties.
CREATE TABLE IF NOT EXISTS impex_tariff_source_registry (
  id text PRIMARY KEY,
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  jurisdiction_country char(2) NOT NULL,
  source_url text NOT NULL,
  allowed_domains jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(allowed_domains)='array'),
  data_use_status text NOT NULL DEFAULT 'not_reviewed'
    CHECK (data_use_status IN ('not_reviewed','public_official','attribution_required','restricted')),
  terms_evidence_url text NULL,
  terms_reviewed_at timestamptz NULL,
  terms_reviewed_by text NULL,
  source_notes text NULL,
  is_active boolean NOT NULL DEFAULT true,
  last_checked_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO impex_tariff_source_registry
 (id,code,name,jurisdiction_country,source_url,allowed_domains,data_use_status,terms_evidence_url,source_notes)
VALUES
 ('tariff-src-ch-tares','ch_tares_duty_rates','Swiss Federal Customs Tares Duty Rates','CH',
  'https://www.bazg.admin.ch/en/tares-free-data-delivery-on-customers-request',
  '["bazg.admin.ch"]'::jsonb,'not_reviewed',
  'https://www.bazg.admin.ch/en/tares-free-data-delivery-on-customers-request',
  'Official regularly updated Excel tariff files. The authority states the data files are non-binding; legal texts govern. Reuse must follow applicable licence provisions and cite the source.'),
 ('tariff-src-pk-fbr','pk_fbr_customs_tariff_2026_27','Pakistan FBR Customs Tariff FY 2026-27','PK',
  'https://fbr.gov.pk/categ/laws/144','["fbr.gov.pk","download1.fbr.gov.pk"]'::jsonb,'not_reviewed',
  'https://fbr.gov.pk/categ/laws/144',
  'Official Pakistan Customs Tariff and related schedules/SROs. Rates must be loaded by effective date and tariff line; additional customs and regulatory duties may be notified separately.')
ON CONFLICT (code) DO NOTHING;

CREATE TABLE IF NOT EXISTS impex_tariff_schedule (
  id text PRIMARY KEY,
  source_registry_id text NOT NULL REFERENCES impex_tariff_source_registry(id) ON DELETE RESTRICT,
  source_version text NOT NULL,
  source_record_id text NULL,
  jurisdiction_country char(2) NOT NULL,
  origin_country char(2) NULL,
  hs_code text NOT NULL,
  tariff_line_code text NOT NULL,
  description text NOT NULL,
  effective_from date NOT NULL,
  effective_until date NULL,
  source_url text NOT NULL,
  legal_reference text NULL,
  data_status text NOT NULL CHECK (data_status IN ('official','non_binding','manual_review')),
  coverage_status text NOT NULL DEFAULT 'partial' CHECK (coverage_status IN ('partial','base_duty_only','complete_duty_components')),
  raw_record jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(raw_record)='object'),
  source_retrieved_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (effective_until IS NULL OR effective_until>=effective_from)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_tariff_schedule_version
  ON impex_tariff_schedule(source_registry_id,source_version,jurisdiction_country,
     COALESCE(origin_country,''),tariff_line_code,effective_from);
CREATE INDEX IF NOT EXISTS idx_impex_tariff_schedule_lookup
  ON impex_tariff_schedule(jurisdiction_country,hs_code,effective_from DESC);
CREATE INDEX IF NOT EXISTS idx_impex_tariff_schedule_origin
  ON impex_tariff_schedule(jurisdiction_country,origin_country,tariff_line_code,effective_from DESC);

CREATE TABLE IF NOT EXISTS impex_tariff_component (
  id text PRIMARY KEY,
  tariff_schedule_id text NOT NULL REFERENCES impex_tariff_schedule(id) ON DELETE RESTRICT,
  component_code text NOT NULL,
  component_name text NOT NULL,
  component_kind text NOT NULL DEFAULT 'customs_duty'
    CHECK (component_kind IN ('customs_duty','additional_customs_duty','regulatory_duty','excise','import_tax','fee','other')),
  rate_type text NOT NULL CHECK (rate_type IN ('ad_valorem','specific','compound','exempt','unknown')),
  ad_valorem_pct numeric(9,6) NULL CHECK (ad_valorem_pct IS NULL OR ad_valorem_pct BETWEEN 0 AND 100),
  specific_amount numeric(18,6) NULL CHECK (specific_amount IS NULL OR specific_amount>=0),
  specific_currency char(3) NULL,
  specific_unit text NULL CHECK (specific_unit IS NULL OR specific_unit IN
    ('kg_gross','100kg_gross','kg_net','100kg_net','piece','litre')),
  source_notes text NULL,
  calculation_basis jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(calculation_basis)='object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tariff_schedule_id,component_code),
  CHECK (
    (rate_type='ad_valorem' AND ad_valorem_pct IS NOT NULL AND specific_amount IS NULL AND specific_currency IS NULL AND specific_unit IS NULL)
    OR (rate_type='specific' AND ad_valorem_pct IS NULL AND specific_amount IS NOT NULL AND specific_currency IS NOT NULL AND specific_unit IS NOT NULL)
    OR (rate_type='compound' AND ad_valorem_pct IS NOT NULL AND specific_amount IS NOT NULL AND specific_currency IS NOT NULL AND specific_unit IS NOT NULL)
    OR (rate_type IN ('exempt','unknown') AND ad_valorem_pct IS NULL AND specific_amount IS NULL AND specific_currency IS NULL AND specific_unit IS NULL)
  )
);
CREATE INDEX IF NOT EXISTS idx_impex_tariff_component_schedule
  ON impex_tariff_component(tariff_schedule_id,component_code);

ALTER TABLE impex_landed_cost_scenario
  ADD COLUMN IF NOT EXISTS tariff_schedule_id text NULL REFERENCES impex_tariff_schedule(id) ON DELETE RESTRICT,
  ADD COLUMN IF NOT EXISTS gross_weight_kg numeric(18,6) NULL CHECK (gross_weight_kg IS NULL OR gross_weight_kg>=0),
  ADD COLUMN IF NOT EXISTS net_weight_kg numeric(18,6) NULL CHECK (net_weight_kg IS NULL OR net_weight_kg>=0);
CREATE INDEX IF NOT EXISTS idx_impex_landed_cost_tariff
  ON impex_landed_cost_scenario(tariff_schedule_id) WHERE tariff_schedule_id IS NOT NULL;

CREATE OR REPLACE FUNCTION impex_prevent_tariff_reference_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'tariff reference records are versioned and immutable';
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_tariff_schedule_immutable ON impex_tariff_schedule;
CREATE TRIGGER trg_impex_tariff_schedule_immutable
  BEFORE UPDATE OR DELETE ON impex_tariff_schedule
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_tariff_reference_mutation();
DROP TRIGGER IF EXISTS trg_impex_tariff_component_immutable ON impex_tariff_component;
CREATE TRIGGER trg_impex_tariff_component_immutable
  BEFORE UPDATE OR DELETE ON impex_tariff_component
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_tariff_reference_mutation();
