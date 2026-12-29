-- IMPEX-owned supplier-specific order records created from accepted RFQ awards.
ALTER TABLE impex_trade_order
  ALTER COLUMN saleor_warehouse_id DROP NOT NULL;
ALTER TABLE impex_trade_order
  DROP CONSTRAINT IF EXISTS impex_trade_order_status_check;
ALTER TABLE impex_trade_order
  ADD CONSTRAINT impex_trade_order_status_check
  CHECK (status IN ('accepted','acknowledged','processing','fulfilled','cancelled','reconciliation_required'));
ALTER TABLE impex_trade_order
  ADD COLUMN IF NOT EXISTS accepted_at timestamptz NOT NULL DEFAULT now();

CREATE INDEX IF NOT EXISTS idx_impex_trade_order_supplier_status
  ON impex_trade_order(supplier_business_id,status,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_impex_trade_order_group
  ON impex_trade_order(trade_order_group_id,created_at);

CREATE TABLE IF NOT EXISTS impex_trade_order_item (
  id text PRIMARY KEY,
  trade_order_id text NOT NULL REFERENCES impex_trade_order(id) ON DELETE RESTRICT,
  rfq_item_id text NOT NULL REFERENCES impex_rfq_item(id) ON DELETE RESTRICT,
  product_id text NOT NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  supplier_listing_id text NOT NULL REFERENCES impex_supplier_listing(id) ON DELETE RESTRICT,
  offer_price_id text NOT NULL REFERENCES impex_offer_price(id) ON DELETE RESTRICT,
  sku text NULL,
  product_name text NOT NULL,
  currency char(3) NOT NULL,
  unit_price numeric(18,6) NOT NULL CHECK (unit_price >= 0),
  unit text NOT NULL,
  quantity numeric(18,6) NOT NULL CHECK (quantity > 0),
  validity_date date NOT NULL,
  delivery_terms text NOT NULL,
  notes text NULL,
  line_snapshot jsonb NOT NULL CHECK (jsonb_typeof(line_snapshot)='object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (trade_order_id,rfq_item_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_trade_order_item_order
  ON impex_trade_order_item(trade_order_id,created_at);

CREATE OR REPLACE FUNCTION impex_prevent_trade_order_item_rewrite()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.rfq_item_id IS DISTINCT FROM NEW.rfq_item_id
     OR OLD.product_id IS DISTINCT FROM NEW.product_id
     OR OLD.supplier_listing_id IS DISTINCT FROM NEW.supplier_listing_id
     OR OLD.offer_price_id IS DISTINCT FROM NEW.offer_price_id
     OR OLD.sku IS DISTINCT FROM NEW.sku
     OR OLD.product_name IS DISTINCT FROM NEW.product_name
     OR OLD.currency IS DISTINCT FROM NEW.currency
     OR OLD.unit_price IS DISTINCT FROM NEW.unit_price
     OR OLD.unit IS DISTINCT FROM NEW.unit
     OR OLD.quantity IS DISTINCT FROM NEW.quantity
     OR OLD.validity_date IS DISTINCT FROM NEW.validity_date
     OR OLD.delivery_terms IS DISTINCT FROM NEW.delivery_terms
     OR OLD.notes IS DISTINCT FROM NEW.notes
     OR OLD.line_snapshot IS DISTINCT FROM NEW.line_snapshot THEN
    RAISE EXCEPTION 'accepted trade order item snapshot is immutable';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_trade_order_item_immutable ON impex_trade_order_item;
CREATE TRIGGER trg_impex_trade_order_item_immutable
  BEFORE UPDATE ON impex_trade_order_item
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_trade_order_item_rewrite();

CREATE TABLE IF NOT EXISTS impex_trade_order_event (
  id text PRIMARY KEY,
  trade_order_id text NOT NULL REFERENCES impex_trade_order(id) ON DELETE RESTRICT,
  actor_business_id text NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  actor_user_id text NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  event_type text NOT NULL CHECK (event_type IN ('order_created','status_changed','note_added')),
  from_status text NULL,
  to_status text NULL,
  note text NULL,
  source text NOT NULL DEFAULT 'impex',
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata)='object'),
  occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_trade_order_event_order_time
  ON impex_trade_order_event(trade_order_id,occurred_at DESC,id);

CREATE OR REPLACE FUNCTION impex_prevent_trade_order_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'trade order events are append-only';
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_trade_order_event_no_update ON impex_trade_order_event;
CREATE TRIGGER trg_impex_trade_order_event_no_update
  BEFORE UPDATE OR DELETE ON impex_trade_order_event
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_trade_order_event_mutation();
