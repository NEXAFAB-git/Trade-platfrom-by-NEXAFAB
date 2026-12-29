-- Isolated Saleor POC domain tables. Forward-only; do not use outside spike until reviewed.
CREATE TABLE IF NOT EXISTS impex_product (
  id text PRIMARY KEY,
  name text NOT NULL,
  hs_code text NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Supplier businesses are POC-owned fixtures because main currently exposes only
-- the legacy buyer-business physical table. Do not treat these rows as real accounts.
CREATE TABLE IF NOT EXISTS impex_poc_supplier_business (
  id text PRIMARY KEY,
  name text NOT NULL,
  country_code char(2) NOT NULL,
  status text NOT NULL CHECK (status IN ('active','suspended')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS impex_supplier_offer (
  id text PRIMARY KEY,
  supplier_business_id text NOT NULL REFERENCES impex_poc_supplier_business(id) ON DELETE RESTRICT,
  product_id text NOT NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  saleor_variant_id text NOT NULL,
  saleor_warehouse_id text NOT NULL,
  sku text NOT NULL,
  currency char(3) NOT NULL,
  unit_price numeric(18,6) NOT NULL CHECK (unit_price >= 0),
  unit text NOT NULL,
  min_quantity integer NOT NULL CHECK (min_quantity > 0),
  status text NOT NULL CHECK (status IN ('active','inactive')),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (supplier_business_id, sku)
);
CREATE INDEX IF NOT EXISTS idx_impex_supplier_offer_supplier ON impex_supplier_offer(supplier_business_id, status);

CREATE TABLE IF NOT EXISTS impex_rfq (
  id text PRIMARY KEY,
  buyer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  destination_country char(2) NOT NULL,
  status text NOT NULL CHECK (status IN ('open','closed','awarded','cancelled')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS impex_rfq_item (
  id text PRIMARY KEY,
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE CASCADE,
  product_id text NOT NULL REFERENCES impex_product(id) ON DELETE RESTRICT,
  quantity integer NOT NULL CHECK (quantity > 0),
  unit text NOT NULL
);
CREATE TABLE IF NOT EXISTS impex_rfq_target (
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE CASCADE,
  supplier_business_id text NOT NULL REFERENCES impex_poc_supplier_business(id) ON DELETE RESTRICT,
  PRIMARY KEY (rfq_id, supplier_business_id)
);
CREATE TABLE IF NOT EXISTS impex_supplier_quote (
  id text PRIMARY KEY,
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE RESTRICT,
  supplier_business_id text NOT NULL REFERENCES impex_poc_supplier_business(id) ON DELETE RESTRICT,
  offer_id text NOT NULL REFERENCES impex_supplier_offer(id) ON DELETE RESTRICT,
  currency char(3) NOT NULL,
  unit_price numeric(18,6) NOT NULL CHECK (unit_price >= 0),
  unit text NOT NULL,
  quantity integer NOT NULL CHECK (quantity > 0),
  validity_date date NOT NULL,
  delivery_terms text NOT NULL,
  status text NOT NULL CHECK (status IN ('submitted','accepted','not_selected','withdrawn')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_quote_rfq_supplier ON impex_supplier_quote(rfq_id,supplier_business_id,status);
-- At most one accepted quote per RFQ, even if application-level locking regresses.
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_supplier_quote_one_award_per_rfq
  ON impex_supplier_quote(rfq_id) WHERE status = 'accepted';
CREATE UNIQUE INDEX IF NOT EXISTS uq_impex_supplier_quote_one_active_per_supplier_rfq
  ON impex_supplier_quote(rfq_id, supplier_business_id)
  WHERE status IN ('submitted','accepted');

CREATE TABLE IF NOT EXISTS impex_trade_order_group (
  id text PRIMARY KEY,
  buyer_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  rfq_id text NOT NULL REFERENCES impex_rfq(id) ON DELETE RESTRICT,
  status text NOT NULL,
  accepted_quote_snapshot jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS impex_trade_order (
  id text PRIMARY KEY,
  trade_order_group_id text NOT NULL REFERENCES impex_trade_order_group(id) ON DELETE RESTRICT,
  supplier_business_id text NOT NULL REFERENCES impex_poc_supplier_business(id) ON DELETE RESTRICT,
  saleor_order_id text NULL UNIQUE,
  external_reference text NOT NULL UNIQUE,
  saleor_warehouse_id text NOT NULL,
  status text NOT NULL CHECK (status IN ('creating','draft','reconciliation_required')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (trade_order_group_id,supplier_business_id)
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
