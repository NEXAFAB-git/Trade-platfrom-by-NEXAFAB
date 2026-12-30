-- UN Comtrade reporter/partner country and area reference codes.
CREATE TABLE IF NOT EXISTS impex_trade_country_reference (
  reporter_code integer PRIMARY KEY CHECK (reporter_code >= 0),
  name text NOT NULL,
  iso2 char(2) NULL,
  iso3 char(3) NULL,
  is_group boolean NOT NULL DEFAULT false,
  effective_from date NULL,
  effective_until date NULL,
  source_url text NOT NULL,
  retrieved_at timestamptz NOT NULL,
  CHECK (effective_from IS NULL OR effective_until IS NULL OR effective_until >= effective_from)
);
CREATE INDEX IF NOT EXISTS idx_impex_trade_country_name
  ON impex_trade_country_reference(lower(name));
CREATE INDEX IF NOT EXISTS idx_impex_trade_country_iso
  ON impex_trade_country_reference(iso2,iso3);
