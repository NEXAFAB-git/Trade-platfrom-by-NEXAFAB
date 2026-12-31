-- Optional historical duty/CIF/charges benchmarks reported by providers such as U.S. Census.
-- These measures are not statutory tariff rates or shipment-specific freight quotes.
ALTER TABLE impex_trade_statistic_record
  ADD COLUMN IF NOT EXISTS source_partner_name text,
  ADD COLUMN IF NOT EXISTS calculated_duty_amount numeric(20,6),
  ADD COLUMN IF NOT EXISTS dutiable_value numeric(20,6),
  ADD COLUMN IF NOT EXISTS cif_value numeric(20,6),
  ADD COLUMN IF NOT EXISTS charges_amount numeric(20,6),
  ADD COLUMN IF NOT EXISTS effective_duty_ratio numeric(20,10),
  ADD COLUMN IF NOT EXISTS duty_currency char(3),
  ADD COLUMN IF NOT EXISTS cif_currency char(3),
  ADD COLUMN IF NOT EXISTS charges_currency char(3),
  ADD COLUMN IF NOT EXISTS duty_measure_basis text,
  ADD COLUMN IF NOT EXISTS charges_measure_basis text;

CREATE INDEX IF NOT EXISTS idx_impex_trade_record_duty_benchmark
  ON impex_trade_statistic_record(provider,period_frequency,period,hs_code)
  WHERE calculated_duty_amount IS NOT NULL OR dutiable_value IS NOT NULL;
