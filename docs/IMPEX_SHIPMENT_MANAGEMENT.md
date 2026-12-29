# IMPEX Shipment Management

## Scope
Shipment records are linked to accepted IMPEX supplier-specific orders. A shipment can contain multiple containers and retains origin/destination, carrier, bill of lading, booking number, vessel details, current status, ETA and source-provenanced events.

## APIs
Authenticated buyer/supplier business members:
- `POST /api/businesses/{business_id}/orders/{order_id}/shipments`
- `GET /api/businesses/{business_id}/shipments?page=1&page_size=20`
- `GET /api/businesses/{business_id}/shipments?include_history=true&page=1&page_size=20`
- `GET /api/businesses/{business_id}/shipments/{shipment_id}`
- `POST /api/businesses/{business_id}/shipments/{shipment_id}/events`

Buyer reads require `procurement.read`; buyer shipment creation and manual events require `procurement.write`. Supplier reads and changes require `supplier.manage`. Both parties to the underlying order can access its shipment; unrelated businesses cannot.

## Search filters
- `container_id` — container identifier substring.
- `vessel` — vessel name or IMO substring, including historical milestone records.
- `vessel_imo` — exact seven-digit IMO.
- `status` — normalized shipment status.
- `origin_country`, `destination_country` — ISO-2 country codes.
- `date_from`, `date_to` — inclusive UTC calendar date range over shipment events.
- `include_history=true` — include delivered/cancelled shipments. Default is active-only for the dashboard.

HS code/product, import/export and annual origin/destination trade-statistics filters live in Trade Intelligence, not in container event records.

## Provider integration
- Optional provider: Vizion Container Tracking API.
- Set server-side `VIZION_API_KEY` and configure `IMPEX_PUBLIC_BASE_URL` to a public HTTPS application URL to enable automatic tracking subscriptions.
- IMPEX creates one provider reference per container, using a random per-subscription callback token. Only its hash is stored. Callback URLs and API keys are never persisted in provider metadata.
- If no key or public HTTPS callback URL is configured, shipment creation remains available in manual tracking mode. No live provider data is implied.
- Provider errors leave the IMPEX shipment intact and mark tracking as failed; authorized users can still enter manual events.
- Webhooks are authenticated by the high-entropy callback token, matched to the stored provider reference and organization, and deduplicated by provider update ID.
- The raw provider update is retained in a provider-delivery record. Milestones are separately normalized and deduplicated using a deterministic hash of reference plus milestone payload.

## Event and status semantics
- Normalized milestone types include booking, origin gate-in, vessel loading/departure, transshipment, vessel arrival, discharge, destination gate-out, delivery, customs hold and exception.
- Planned milestones are stored as estimates and may update ETA, but never advance current shipment status.
- Actual milestones update current status using the latest actual event timestamp; older late-arriving events do not roll the current state backwards.
- Delivered and cancelled shipments leave the active dashboard and remain available in Shipment History.
- Shipment events are append-only. The original provider payload, source, event time, planned/actual flag, location and vessel identity are retained.
- Manual events are clearly labelled `user_entered`; they are not presented as carrier-confirmed facts.

## Container and vessel identity limits
Container IDs are structurally checked for four letters plus seven digits; this is not a full ISO 6346 check-digit verification. Vessel IMO is validated as seven digits. Vessel name/IMO values are retained when supplied by provider milestones or manual evidence. No independent AIS position is claimed by this milestone.

## Boundaries
No payment, customs release, terminal gate confirmation beyond provider-sourced events, or delivery proof is fabricated. Live tracking requires the user's own provider credentials and a reachable HTTPS webhook. VesselFinder/M arineTraffic AIS position integration and provider-specific reconciliation remain future work.
