-- Versioned, auditable landed-cost estimates. Values are estimates, never customs assessments.
CREATE TABLE IF NOT EXISTS impex_landed_cost_scenario (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  created_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  name text NOT NULL,
  product_id text NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  hs_code_id text NULL REFERENCES impex_hs_code(id) ON DELETE RESTRICT,
  origin_country char(2) NOT NULL,
  destination_country char(2) NOT NULL,
  quantity numeric(18,6) NOT NULL CHECK (quantity > 0),
  unit text NOT NULL,
  base_currency char(3) NOT NULL,
  incoterm text NULL CHECK (incoterm IS NULL OR incoterm IN
    ('EXW','FCA','FAS','FOB','CFR','CIF','CPT','CIP','DAP','DPU','DDP')),
  duty_rate_pct numeric(9,6) NULL CHECK (duty_rate_pct IS NULL OR duty_rate_pct BETWEEN 0 AND 100),
  duty_rate_source text NULL,
  tax_rate_pct numeric(9,6) NULL CHECK (tax_rate_pct IS NULL OR tax_rate_pct BETWEEN 0 AND 100),
  tax_rate_source text NULL,
  calculation_version text NOT NULL,
  completeness_status text NOT NULL CHECK (completeness_status IN ('complete','partial')),
  missing_inputs jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(missing_inputs)='array'),
  input_snapshot jsonb NOT NULL CHECK (jsonb_typeof(input_snapshot)='object'),
  result_snapshot jsonb NOT NULL CHECK (jsonb_typeof(result_snapshot)='object'),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_landed_cost_business_created
  ON impex_landed_cost_scenario(business_id,created_at DESC,id);
CREATE INDEX IF NOT EXISTS idx_impex_landed_cost_product
  ON impex_landed_cost_scenario(product_id,hs_code_id)
  WHERE product_id IS NOT NULL OR hs_code_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS impex_landed_cost_component (
  id text PRIMARY KEY,
  scenario_id text NOT NULL REFERENCES impex_landed_cost_scenario(id) ON DELETE CASCADE,
  component_type text NOT NULL CHECK (component_type IN
    ('goods_value','freight','insurance','handling','other_charges',
     'customs_value','import_duty','import_tax')),
  amount numeric(18,6) NOT NULL CHECK (amount >= 0),
  currency char(3) NOT NULL,
  fx_rate numeric(24,12) NOT NULL CHECK (fx_rate > 0),
  base_amount numeric(18,6) NOT NULL CHECK (base_amount >= 0),
  fx_source text NOT NULL,
  fx_effective_date date NULL,
  fx_retrieved_at timestamptz NOT NULL,
  calculation_basis jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(calculation_basis)='object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (scenario_id,component_type)
);
CREATE INDEX IF NOT EXISTS idx_impex_landed_cost_component_scenario
  ON impex_landed_cost_component(scenario_id,component_type);

CREATE OR REPLACE FUNCTION impex_prevent_landed_cost_snapshot_rewrite()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.input_snapshot IS DISTINCT FROM NEW.input_snapshot
     OR OLD.result_snapshot IS DISTINCT FROM NEW.result_snapshot
     OR OLD.calculation_version IS DISTINCT FROM NEW.calculation_version THEN
    RAISE EXCEPTION 'landed cost calculation snapshots are immutable';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_landed_cost_snapshot_immutable ON impex_landed_cost_scenario;
CREATE TRIGGER trg_impex_landed_cost_snapshot_immutable
  BEFORE UPDATE OF input_snapshot,result_snapshot,calculation_version
  ON impex_landed_cost_scenario
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_landed_cost_snapshot_rewrite();
