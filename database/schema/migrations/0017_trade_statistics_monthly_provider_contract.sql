-- Extend source-provenanced trade observations to monthly datasets and provider-native codes.
-- Forward-only: existing annual Comtrade observations remain valid and are backfilled as annual.
ALTER TABLE impex_trade_statistic_record
  DROP CONSTRAINT IF EXISTS impex_trade_statistic_record_period_check;

ALTER TABLE impex_trade_statistic_record
  ALTER COLUMN reporter_code DROP NOT NULL,
  ALTER COLUMN partner_code DROP NOT NULL;

ALTER TABLE impex_trade_statistic_record
  ADD COLUMN IF NOT EXISTS period_frequency text NOT NULL DEFAULT 'annual'
    CHECK (period_frequency IN ('annual','monthly')),
  ADD COLUMN IF NOT EXISTS source_reporter_code text,
  ADD COLUMN IF NOT EXISTS source_partner_code text,
  ADD COLUMN IF NOT EXISTS classification_system text NOT NULL DEFAULT 'HS',
  ADD COLUMN IF NOT EXISTS classification_version text,
  ADD COLUMN IF NOT EXISTS source_dataset text,
  ADD COLUMN IF NOT EXISTS source_revision text,
  ADD COLUMN IF NOT EXISTS suppression_status text NOT NULL DEFAULT 'unknown'
    CHECK (suppression_status IN ('none','partial','complete','unknown')),
  ADD COLUMN IF NOT EXISTS valuation_basis text;

ALTER TABLE impex_trade_statistic_record
  ADD CONSTRAINT impex_trade_statistic_record_period_format_check
  CHECK (
    (period_frequency='annual' AND period ~ '^[0-9]{4}$')
    OR
    (period_frequency='monthly' AND period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')
  );

UPDATE impex_trade_statistic_record
SET source_reporter_code=COALESCE(source_reporter_code,reporter_code::text),
    source_partner_code=COALESCE(source_partner_code,partner_code::text)
WHERE source_reporter_code IS NULL OR source_partner_code IS NULL;

CREATE INDEX IF NOT EXISTS idx_impex_trade_record_provider_period
  ON impex_trade_statistic_record(provider,period_frequency,period,hs_code);
