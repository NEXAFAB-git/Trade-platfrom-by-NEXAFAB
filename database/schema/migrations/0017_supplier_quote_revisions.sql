-- Versioned supplier quote revisions. A revision supersedes the prior submitted quote
-- rather than rewriting its commercial terms.
ALTER TABLE impex_supplier_quote
  DROP CONSTRAINT IF EXISTS impex_supplier_quote_status_check;
ALTER TABLE impex_supplier_quote
  ADD CONSTRAINT impex_supplier_quote_status_check
  CHECK (status IN ('submitted','accepted','not_selected','withdrawn','superseded'));
ALTER TABLE impex_supplier_quote
  ADD COLUMN IF NOT EXISTS revision_number integer NOT NULL DEFAULT 1 CHECK (revision_number > 0),
  ADD COLUMN IF NOT EXISTS supersedes_quote_id text NULL REFERENCES impex_supplier_quote(id) ON DELETE RESTRICT,
  ADD COLUMN IF NOT EXISTS revision_note text NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_supplier_quote_revision
  ON impex_supplier_quote(rfq_id,supplier_business_id,revision_number);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_quote_supersedes
  ON impex_supplier_quote(supersedes_quote_id) WHERE supersedes_quote_id IS NOT NULL;

CREATE OR REPLACE FUNCTION impex_prevent_supplier_quote_item_rewrite()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'submitted supplier quote items are immutable; submit a new revision';
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_supplier_quote_item_immutable ON impex_supplier_quote_item;
CREATE TRIGGER trg_impex_supplier_quote_item_immutable
  BEFORE UPDATE ON impex_supplier_quote_item
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_supplier_quote_item_rewrite();
