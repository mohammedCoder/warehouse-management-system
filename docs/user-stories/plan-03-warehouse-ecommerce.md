# Plan 3 — Warehouse execution and e-commerce fulfilment

**Priority:** P1 pilot, followed by P2 returns  
**Stories:** US-011–US-018, US-023–US-024  
**Depends on:** Plan 1 tenant isolation; receiving/stock events from Plan 2 for inbound-to-outbound traceability.

**Implementation status:** Core portal orders, putaway, allocation, scan-confirmed picking, dispatch/tracking, and returns are implemented. Pick scans now accept a stable request UUID: exact retries return current server state and key reuse with different scan details is rejected. This is not a complete fulfillment certification: pack verification, durable handheld offline queues, and replay guarantees for every movement/dispatch operation still require work and end-to-end operational acceptance. Do not treat the pilot gate below as passed.

## US-011 — Put away received stock

**As a warehouse operator,** I want to move received goods to a suitable storage location so stock is findable and fulfilment-ready.

- Destination validation considers facility, capacity, client/product restrictions, and stock status.
- Source handling unit and destination are scanned or explicitly confirmed.
- Completion records one atomic, auditable stock movement; retries cannot duplicate or lose stock.
- Quarantined stock cannot be put into ordinary available storage without authorized release.

## US-012 — Track lots, serials, and expiry

**As a client,** I want stock tracked by relevant identifiers so I can trace and control it.

- Product/client settings determine required lot, serial, expiry, or production-date fields.
- Receiving validates required values and all later movements preserve them.
- Authorized users can trace an identifier to receipt, current stock, movements, and outbound orders.
- Expired or held stock is excluded from eligible allocation.

## US-013 — Allocate and replenish stock

**As a fulfilment supervisor,** I want allocation to follow configured stock rules so pickers receive reliable work.

- Allocation respects client, facility, stock status, reservations, and applicable lot/expiry rules.
- Insufficient stock cannot be over-reserved and is reported clearly.
- Release/reallocation requires authorization and an audit reason.
- Replenishment work can be generated from configured pick-face thresholds.

## US-014 — Complete blind cycle counts

**As a warehouse operator,** I want to count assigned locations without seeing expected quantities so counts are independent.

- Count entry accepts scanned location/product identifiers and non-negative quantities.
- Counter cannot access expected quantity before submission; empty locations require explicit confirmation.
- Changed/new stock since snapshot is detected before reconciliation.
- Variances follow recount/approval rules and approved adjustments create auditable movements.

## US-015 — Import or receive an outbound order

**As a client,** I want to submit orders through the portal, API, or validated file so the warehouse can fulfil them.

- Orders include a client-unique reference, ship-to details, requested items/quantities, service level, and requested ship date where applicable.
- Duplicate references are idempotent; invalid products, quantities, addresses, or facilities are rejected clearly.
- Accepted order lifecycle and cancellation constraints are visible.

## US-016 — Pick, pack, and verify an order

**As a warehouse operator,** I want guided pick and pack tasks with scan verification so the right goods ship.

- Tasks show order, location, product, quantity, and applicable lot/serial constraints.
- Wrong product/location/lot or quantity is detected and cannot be silently confirmed.
- Short picks create a reviewable exception and do not mark the order fully fulfilled.
- Completion updates stock and reservations with auditable movements.

## US-017 — Dispatch and track shipments

**As a fulfilment operator,** I want to confirm dispatch and record carrier tracking so clients can follow shipments.

- Dispatch records time, packages, carrier/service, and tracking reference when available.
- Dispatch status changes only after required checks and stock updates succeed.
- Carrier events are recorded with source/time; retries do not duplicate shipment events.
- Client users can see only their own shipment information.

## US-018 — Process returns and disposition

**As a returns operator,** I want to inspect returned goods and choose a disposition so unverified goods do not become sellable.

- Returns link to an outbound order or include an explicit unlinked-return reason.
- Each returned quantity receives a restock, quarantine, repair, or disposal disposition.
- Only authorized disposition can increase available stock; decisions and movements are auditable.

## US-023 — Provide a self-service client portal

**As a 3PL client user,** I want to see my inventory and operational work in one portal.

- Client users view authorized inventory, ASNs, receipts, orders, shipments, exceptions, and documents.
- Portal users can submit supported ASNs/orders and see validation results.
- Every search, detail, report, and download enforces client permissions; actions/downloads are audited.

## US-024 — Report inventory and service performance

**As a 3PL client,** I want reliable inventory and activity reports so I can reconcile operations.

- Reports filter by authorized client, facility, date, product, and status.
- On-hand, allocated, held, and available stock have documented definitions.
- Exports use the same permission checks/filters as the UI and trace to underlying transactions.

## Pilot gate

Demonstrate end-to-end traceability from an accepted receipt through putaway and allocation to shipment, with client isolation enforced at each step.
