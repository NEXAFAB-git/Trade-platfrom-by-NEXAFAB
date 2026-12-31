# IMPEX Orders

## Scope
Accepting a supplier quotation creates an IMPEX-owned buyer/supplier order. Saleor remains optional and is not required to create or operate the IMPEX order record.

A trade order group retains the immutable accepted quotation snapshot. Each supplier-specific order contains immutable line snapshots copied from the accepted quote and an append-only event history.

## APIs
Authenticated business members:
- `GET /api/businesses/{business_id}/orders?page=1&page_size=20`
- `GET /api/businesses/{business_id}/orders/{order_id}`
- `POST /api/businesses/{business_id}/orders/{order_id}/status`

The buyer side requires `procurement.read` for reads and `procurement.write` for status changes. The supplier side requires `supplier.manage`. Both sides can view the same commercial line snapshots and status event history. Other businesses cannot access the order by guessing its ID.

## Order creation
When a buyer accepts a submitted quote, the same database transaction:
1. Locks the RFQ and quote, then validates the supplier remains active, approved and published.
2. Revalidates every quoted line, listing and offer validity.
3. Writes the immutable accepted quote group snapshot.
4. Creates one supplier-specific IMPEX order and immutable line records.
5. Creates the initial `order_created` event.
6. Awards the quote and closes the RFQ.

The generated IMPEX external reference is stable and independent of any Saleor ID. Saleor order and warehouse IDs are nullable; this milestone does not create Saleor orders or call external commerce APIs.

## Status transitions
- Buyer: `accepted -> cancelled` or `acknowledged -> cancelled`.
- Supplier: `accepted -> acknowledged|cancelled`; `acknowledged -> processing|cancelled`; `processing -> fulfilled`.
- Cancellation requires a note. Invalid or stale transitions return conflict responses.
- `fulfilled` is the supplier's order-completion confirmation. It is not proof of shipment delivery; shipment tracking and evidence are a separate domain.

Every status transition creates an append-only event with actor business/user, previous status, new status and timestamp. Commercial order line snapshots and event history cannot be rewritten through the database.

## Boundaries
- No payment capture, escrow, invoicing, inventory reservation or warehouse orchestration.
- No Saleor order synchronization until the commerce integration is explicitly approved and its idempotent reconciliation workflow is implemented.
- Shipment creation, carrier tracking, container/vessel identification and delivery evidence remain in Shipment Management.
- Accepted RFQ/quote snapshots are immutable; negotiated revisions must be recorded before award, not silently applied to an accepted order.
