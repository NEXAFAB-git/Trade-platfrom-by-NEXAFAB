-- Provider-neutral shipment tracking, container identifiers and immutable event history.
CREATE TABLE IF NOT EXISTS impex_shipment (
  id text PRIMARY KEY,
  trade_order_id text NOT NULL REFERENCES impex_trade_order(id) ON DELETE RESTRICT,
  tracking_reference text NOT NULL UNIQUE,
  carrier_scac text NULL CHECK (carrier_scac IS NULL OR carrier_scac ~ '^[A-Z0-9]{2,4}$'),
  bill_of_lading text NULL,
  booking_number text NULL,
  origin_unlocode char(5) NULL,
  destination_unlocode char(5) NULL,
  origin_country char(2) NULL,
  destination_country char(2) NULL,
  vessel_name text NULL,
  vessel_imo text NULL CHECK (vessel_imo IS NULL OR vessel_imo ~ '^[0-9]{7}$'),
  current_status text NOT NULL DEFAULT 'pending'
    CHECK (current_status IN ('pending','booked','in_transit','arrived','available','delivered','exception','cancelled','unknown')),
  tracking_status text NOT NULL DEFAULT 'manual'
    CHECK (tracking_status IN ('manual','pending','subscribed','paused','failed','completed')),
  current_eta timestamptz NULL,
  departed_at timestamptz NULL,
  arrived_at timestamptz NULL,
  delivered_at timestamptz NULL,
  last_event_at timestamptz NULL,
  is_active boolean NOT NULL DEFAULT true,
  created_by_business_id text NOT NULL REFERENCES impex_buyer_business(id) ON DELETE RESTRICT,
  created_by_user_id text NOT NULL REFERENCES impex_user(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_order_status
  ON impex_shipment(trade_order_id,current_status,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_active_status
  ON impex_shipment(current_status,updated_at DESC) WHERE is_active;
CREATE INDEX IF NOT EXISTS idx_impex_shipment_vessel
  ON impex_shipment(vessel_imo,vessel_name);

CREATE TABLE IF NOT EXISTS impex_shipment_container (
  id text PRIMARY KEY,
  shipment_id text NOT NULL REFERENCES impex_shipment(id) ON DELETE RESTRICT,
  container_id text NOT NULL CHECK (container_id ~ '^[A-Z]{4}[0-9]{7}$'),
  container_iso text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (shipment_id,container_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_container_id
  ON impex_shipment_container(container_id,shipment_id);

CREATE TABLE IF NOT EXISTS impex_shipment_provider_subscription (
  id text PRIMARY KEY,
  shipment_id text NOT NULL REFERENCES impex_shipment(id) ON DELETE RESTRICT,
  container_id text NOT NULL,
  provider text NOT NULL,
  external_reference_id text NULL,
  organization_id text NULL,
  callback_token_hash text NOT NULL UNIQUE,
  status text NOT NULL CHECK (status IN ('pending','subscribed','paused','failed','completed')),
  provider_metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(provider_metadata)='object'),
  last_received_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider,external_reference_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_subscription_shipment
  ON impex_shipment_provider_subscription(shipment_id,status);

CREATE TABLE IF NOT EXISTS impex_shipment_provider_delivery (
  id text PRIMARY KEY,
  provider text NOT NULL,
  external_event_id text NOT NULL,
  subscription_id text NOT NULL REFERENCES impex_shipment_provider_subscription(id) ON DELETE RESTRICT,
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'),
  received_at timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz NULL,
  processing_error text NULL,
  UNIQUE (provider,external_event_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_delivery_pending
  ON impex_shipment_provider_delivery(received_at)
  WHERE processed_at IS NULL;

CREATE TABLE IF NOT EXISTS impex_shipment_event (
  id text PRIMARY KEY,
  shipment_id text NOT NULL REFERENCES impex_shipment(id) ON DELETE RESTRICT,
  provider text NOT NULL,
  provider_event_id text NULL,
  event_type text NOT NULL CHECK (event_type IN
    ('booking_confirmed','gate_in_origin','loaded_on_vessel','vessel_departed','transshipment',
     'vessel_arrived','discharged','gate_out_destination','delivered','customs_hold','exception','other')),
  description text NOT NULL,
  raw_description text NULL,
  status_after text NULL CHECK (status_after IS NULL OR status_after IN
    ('booked','in_transit','arrived','available','delivered','exception','cancelled','unknown')),
  occurred_at timestamptz NOT NULL,
  planned boolean NOT NULL DEFAULT false,
  location jsonb NULL CHECK (location IS NULL OR jsonb_typeof(location)='object'),
  vessel_name text NULL,
  vessel_imo text NULL,
  source text NOT NULL,
  raw_payload jsonb NOT NULL CHECK (jsonb_typeof(raw_payload)='object'),
  received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider,provider_event_id)
);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_event_time
  ON impex_shipment_event(shipment_id,occurred_at DESC,id);
CREATE INDEX IF NOT EXISTS idx_impex_shipment_event_vessel
  ON impex_shipment_event(vessel_imo,occurred_at DESC)
  WHERE vessel_imo IS NOT NULL;

CREATE OR REPLACE FUNCTION impex_prevent_shipment_event_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'shipment events are append-only';
END;
$$;
DROP TRIGGER IF EXISTS trg_impex_shipment_event_no_update ON impex_shipment_event;
CREATE TRIGGER trg_impex_shipment_event_no_update
  BEFORE UPDATE OR DELETE ON impex_shipment_event
  FOR EACH ROW EXECUTE FUNCTION impex_prevent_shipment_event_mutation();
