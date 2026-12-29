-- Canonical IMPEX marketplace/workflow entities required by the Saleor integration.
-- Business identity is reused from the existing canonical impex_buyer_business table.
-- That physical table currently carries a legacy name; the logical domain entity is Business.
-- Saleor remains a separate database and is referenced only by external IDs.

CREATE TABLE IF NOT EXISTS impex_product (
  id text PRIMARY KEY,
  name text NOT NULL,
  description text NULL,
  category text NULL,
  hs_code text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS impex_supplier_listing (
  id text PRIMARY KEY,
  supplier_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  product_id text NOT NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  saleor_variant_id text NOT NULL,
  saleor_warehouse_id text NOT NULL,
  sku text NOT NULL,
  origin_country char(2) NULL,
  lead_time_days integer NULL CHECK (lead_time_days IS NULL OR lead_time_days >= 0),
  status text NOT NULL CHECK (status IN ('active','inactive','suspended')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (supplier_business_id, sku)
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_listing_business_status
  ON impex_supplier_listing(supplier_business_id, status);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_listing_product
  ON impex_supplier_listing(product_id, status);

CREATE TABLE IF NOT EXISTS impex_offer_price (
  id text PRIMARY KEY,
  supplier_listing_id text NOT NULL REFERENCES impex_supplier_listing(id) ON DELETE RESTRICT,
  currency char(3) NOT NULL,
  unit_price numeric(18,6) NOT NULL CHECK (unit_price >= 0),
  unit text NOT NULL,
  min_quantity numeric(18,6) NOT NULL CHECK (min_quantity > 0),
  valid_from date NULL,
  valid_until date NULL,
  source_status text NOT NULL DEFAULT 'declared'
    CHECK (source_status IN ('declared','verified','expired','rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (valid_from IS NULL OR valid_until IS NULL OR valid_until >= valid_from)
);
CREATE INDEX IF NOT EXISTS idx_impex_offer_price_listing
  ON impex_offer_price(supplier_listing_id, source_status);

CREATE TABLE IF NOT EXISTS impex_rfq (
  id text PRIMARY KEY,
  buyer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  destination_country char(2) NOT NULL,
  requested_delivery_date date NULL,
  buyer_details jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL CHECK (status IN ('open','closed','awarded','cancelled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_rfq_buyer_status
  ON impex_rfq(buyer_business_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS impex_rfq_item (
  id text PRIMARY KEY,
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE CASCADE,
  product_id text NOT NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  quantity numeric(18,6) NOT NULL CHECK (quantity > 0),
  unit text NOT NULL,
  specifications jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_impex_rfq_item_rfq ON impex_rfq_item(rfq_id);

CREATE TABLE IF NOT EXISTS impex_rfq_invitation (
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE CASCADE,
  supplier_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  response_status text NOT NULL DEFAULT 'invited'
    CHECK (response_status IN ('invited','declined','responded','withdrawn')),
  invited_at timestamptz NOT NULL DEFAULT now(),
  responded_at timestamptz NULL,
  PRIMARY KEY (rfq_id, supplier_business_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_rfq_invitation_supplier
  ON impex_rfq_invitation(supplier_business_id, response_status);

CREATE TABLE IF NOT EXISTS impex_supplier_quote (
  id text PRIMARY KEY,
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE RESTRICT,
  supplier_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  status text NOT NULL CHECK (status IN ('submitted','accepted','not_selected','withdrawn')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_quote_rfq_supplier
  ON impex_supplier_quote(rfq_id, supplier_business_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_supplier_quote_one_award_per_rfq
  ON impex_supplier_quote(rfq_id) WHERE status = 'accepted';
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_supplier_quote_one_active_per_supplier_rfq
  ON impex_supplier_quote(rfq_id, supplier_business_id)
  WHERE status IN ('submitted','accepted');

CREATE TABLE IF NOT EXISTS impex_supplier_quote_item (
  id text PRIMARY KEY,
  quote_id text NOT NULL REFERENCES impex_supplier_quote(id) ON DELETE CASCADE,
  rfq_item_id text NOT NULL REFERENCES impex_rfq_item(id) ON DELETE RESTRICT,
  supplier_listing_id text NOT NULL REFERENCES impex_supplier_listing(id) ON DELETE RESTRICT,
  offer_price_id text NOT NULL REFERENCES impex_offer_price(id) ON DELETE RESTRICT,
  currency char(3) NOT NULL,
  unit_price numeric(18,6) NOT NULL CHECK (unit_price >= 0),
  unit text NOT NULL,
  quantity numeric(18,6) NOT NULL CHECK (quantity > 0),
  validity_date date NOT NULL,
  delivery_terms text NOT NULL,
  notes text NULL
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_quote_item_quote
  ON impex_supplier_quote_item(quote_id);

CREATE TABLE IF NOT EXISTS impex_trade_order_group (
  id text PRIMARY KEY,
  buyer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE RESTRICT,
  status text NOT NULL,
  accepted_quote_snapshot jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION impex_prevent_accepted_snapshot_rewrite()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.accepted_quote_snapshot IS DISTINCT FROM NEW.accepted_quote_snapshot THEN
    RAISE EXCEPTION 'accepted quote snapshot is immutable';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_accepted_snapshot_immutable ON impex_trade_order_group;
CREATE TRIGGER trg_impex_accepted_snapshot_immutable
  BEFORE UPDATE OF accepted_quote_snapshot ON impex_trade_order_group
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_accepted_snapshot_rewrite();

CREATE TABLE IF NOT EXISTS impex_trade_order (
  id text PRIMARY KEY,
  trade_order_group_id text NOT NULL REFERENCES impex_trade_order_group(id) ON DELETE RESTRICT,
  supplier_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  saleor_order_id text NULL UNIQUE,
  external_reference text NOT NULL UNIQUE,
  saleor_warehouse_id text NOT NULL,
  status text NOT NULL CHECK (status IN ('creating','draft','reconciliation_required')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (trade_order_group_id, supplier_business_id)
);

CREATE TABLE IF NOT EXISTS impex_saleor_webhook_event (
  id text PRIMARY KEY,
  event_key text NOT NULL UNIQUE,
  event_type text NOT NULL,
  saleor_object_id text NOT NULL,
  payload jsonb NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz NULL,
  processing_error text NULL
);
