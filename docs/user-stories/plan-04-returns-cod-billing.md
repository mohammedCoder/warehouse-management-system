# Plan 4 — Returns, delivery exceptions, and 3PL billing

**Priority:** P2 growth  
**Stories:** US-019, US-025–US-026  
**Depends on:** Plan 1 client separation and Plan 3 operational events.

**Implementation status:** Delivery outcomes, COD collection/settlement, billable event review, effective-dated rates, billing runs, and charge-review exports are implemented as operational workflows. Billing remains a candidate-charge and review/export feature—not accounting, tax invoicing, or automated jurisdictional tax calculation. Client/carrier settlement integrations and production acceptance remain open.

## US-019 — Handle cash-on-delivery and delivery exceptions

**As a client,** I want delivery and cash-on-delivery outcomes recorded so failed deliveries and collections can be reconciled.

- COD amount/currency are recorded only for supported client/carrier workflows.
- Delivery attempts, failure reasons, collection status, and settlement references are separate events.
- Collection is not considered settled revenue until reconciliation.
- Authorized users can report outstanding amounts and failed-delivery returns by client and period.

## US-025 — Record billable warehouse events

**As a 3PL finance user,** I want operational work captured as candidate billable events so charges can be checked against contracts.

- Configurable event types cover agreed services such as receiving, storage, picks, packing, returns, and value-added work.
- Every candidate event links to client, source transaction, time, quantity/unit, and rate reference.
- Reprocessing an operational event cannot duplicate charges.
- Authorized review/adjustment records actor and reason.

## US-026 — Produce a client charge summary

**As a 3PL finance user,** I want to review charges for a billing period and export a summary to prepare an invoice.

- Client rate cards are versioned and effective-dated.
- A charge run identifies missing rates, disputed events, and adjustments before finalization.
- Finalized summaries preserve the rate version and source events.
- Initial delivery is a reviewable export; it is not represented as a replacement for accounting or tax invoicing.

## Review decisions

- Confirm charging units, minimums, rounding, free storage periods, and how adjustments are approved.
- Confirm supported COD carriers, currencies, settlement sources, and who reconciles collections.
- Decide whether returns are in Plan 3 pilot scope or delivered with this phase.
