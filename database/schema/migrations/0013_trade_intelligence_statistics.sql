-- Search history and normalized source-provenanced international merchandise trade statistics.
CREATE TABLE IF NOT EXISTS impex_trade_intelligence_search (
  id text PRIMARY KEY,
  business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  created_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  filters jsonb NOT NULL CHECK (jsonb_typeof(filters)='object'),
  provider text NOT NULL,
  provider_mode text NOT NULL,
  status text NOT NULL CHECK (status IN ('complete','partial')),
  result_count integer NOT NULL DEFAULT 0 CHECK (result_count >= 0),
  source_metadata jsonb NOT NULL CHECK (jsonb_typeof(source_metadata)='object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  retrieved_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_impex_trade_search_business_created
  ON impex_trade_intelligence_search(business_id,created_at DESC,id);

CREATE TABLE IF NOT EXISTS impex_trade_statistic_record (
  id text PRIMARY KEY,
  search_id text NOT NULL REFERENCES impex_trade_intelligence_search(id) ON DELETE CASCADE,
  provider text NOT NULL,
  source_record_id text NOT NULL,
  period text NOT NULL CHECK (period ~ '^[0-9]{4}$'),
  reporter_code integer NOT NULL,
  reporter_iso char(3) NULL,
  partner_code integer NOT NULL,
  partner_iso char(3) NULL,
  flow_code text NOT NULL CHECK (flow_code IN ('M','X','RX','RM','MIP','XIP','MOP','XOP','MIF','XIF','DX','FM')),
  hs_code text NOT NULL,
  commodity_description text NULL,
  trade_value numeric(18,6) NULL CHECK (trade_value IS NULL OR trade_value >= 0),
  trade_value_currency char(3) NULL,
  net_weight_kg numeric(18,6) NULL CHECK (net_weight_kg IS NULL OR net_weight_kg >= 0),
  quantity numeric(18,6) NULL CHECK (quantity IS NULL OR quantity >= 0),
  quantity_unit text NULL,
  estimation_flag boolean NULL,
  publication_date date NULL,
  source_url text NOT NULL,
  raw_record jsonb NOT NULL CHECK (jsonb_typeof(raw_record)='object'),
  retrieved_at timestamptz NOT NULL,
  UNIQUE (search_id,provider,source_record_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_trade_record_search_period
  ON impex_trade_statistic_record(search_id,period,hs_code);
CREATE INDEX IF NOT EXISTS idx_impex_trade_record_flow_countries
  ON impex_trade_statistic_record(flow_code,reporter_code,partner_code,period);
