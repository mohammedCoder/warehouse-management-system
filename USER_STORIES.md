# Product backlog: Kuwait-first 3PL and e-commerce WMS

**Status:** Approved implementation roadmap  
**Scope:** Implementation is proceeding in dependency-ordered phases; this document tracks proposed outcomes, not delivered features.  
**Planning assumption:** First pilot is a Kuwait-based 3PL handling ambient, non-regulated goods for multiple clients, with e-commerce fulfilment as a target workflow.

This backlog describes the proposed product direction, not a statement that the current application already provides these capabilities. Country-specific customs and regulated-goods requirements must be confirmed with the relevant authorities, brokers, and qualified advisers before being represented as compliant.

## Plan documents

The stories are also organized into separate phase documents for implementation and review:

1. [Plan 1 — 3PL client and access foundation](./docs/user-stories/plan-01-3pl-foundation.md) — US-001–US-003
2. [Plan 2 — Client rules, ASN, and inbound receiving](./docs/user-stories/plan-02-asn-receiving.md) — US-004–US-010
3. [Plan 3 — Warehouse execution and e-commerce fulfilment](./docs/user-stories/plan-03-warehouse-ecommerce.md) — US-011–US-018, US-023–US-024
4. [Plan 4 — Returns, delivery exceptions, and 3PL billing](./docs/user-stories/plan-04-returns-cod-billing.md) — US-019, US-025–US-026
5. [Plan 5 — Trade data, regional settings, integrations, and resilience](./docs/user-stories/plan-05-regional-trade-integrations.md) — US-020–US-022, US-027–US-030

Plan 1 is implemented and deployed locally. Plans 2–5 are sequenced behind its client/facility security foundation and remain to be implemented.

## Priority guide

- **P0 — Foundation:** required before safely onboarding multiple 3PL clients.
- **P1 — Pilot:** required for an initial multi-client receiving and fulfilment pilot.
- **P2 — Growth:** valuable next capabilities after the pilot workflows are validated.
- **P3 — Later / discovery:** requires external requirements, data, or integration discovery first.

## Epic 1: 3PL clients, access control, and data separation

### US-001 — Create and manage client accounts (P0)

**As a 3PL administrator,** I want to create and maintain client accounts so that each customer has a defined identity and operational configuration.

**Acceptance criteria**

- An administrator can create, edit, activate, and deactivate a client with a unique client code.
- Client configuration includes a name, contact details, default time zone, supported facilities, and operational status.
- A deactivated client cannot submit new operational work, but its historical records remain available to authorized users.
- Changes to client configuration are auditable.

### US-002 — Assign users to clients and facilities (P0)

**As a 3PL administrator,** I want to assign users to specific clients and warehouses so that staff access is limited to their responsibilities.

**Acceptance criteria**

- Administrators can grant and revoke client and facility access for a user.
- Staff permissions distinguish operational work from administrative approval and configuration.
- A user with no access to a client or facility cannot view or change its records through the UI, API, exports, or direct resource references.
- Permission changes take effect on subsequent requests and are auditable.

### US-003 — Isolate records between clients (P0)

**As a 3PL client,** I want my inventory and operational records isolated from other clients so that my commercial and stock data remains private.

**Acceptance criteria**

- Client-owned products, inventory, receipts, orders, count tasks, movements, documents, reports, and exports are scoped to the authorized client.
- Attempts to access another client's records are denied without revealing whether the record exists.
- Automated tests cover list, read, create, update, delete, export, and cross-client identifier/reference cases.
- Background or integration workflows preserve the same client scope as interactive requests.

### US-004 — Configure client operating rules (P1)

**As a 3PL administrator,** I want to configure client-specific receiving and fulfilment rules so that shared facilities can operate according to each contract.

**Acceptance criteria**

- Authorized administrators can configure receipt tolerances, allowed units of measure, lot/expiry requirements, and fulfilment handling rules per client.
- Rules are validated and their effective changes are recorded with actor and timestamp.
- The system applies the correct client rules to a transaction and shows the rule responsible for a validation error.
- Defaults can be defined without silently overriding an existing client's explicit settings.

## Epic 2: ASN and inbound receiving

### US-005 — Submit an expected shipment (ASN) (P1)

**As a client or supplier,** I want to submit an advance shipment notice before goods arrive so that the warehouse can plan and receive against what is expected.

**Acceptance criteria**

- An ASN records client, destination facility, sender, unique client reference, expected arrival, and one or more product lines with expected quantities and units.
- Lines can capture product identifiers and, when provided, lot, serial, expiry/production date, carton/pallet hierarchy, and SSCC.
- The system validates client access, facility access, required fields, known product identifiers, and valid quantities before acceptance.
- The submitting party receives an ASN reference and a clear validation result; rejected submissions do not create a partially accepted ASN.

### US-006 — Import ASNs using a validated template (P1)

**As a client operator,** I want to upload an ASN file using a documented template so that I can submit shipments without manually re-keying every line.

**Acceptance criteria**

- An authorized user can download a versioned template and upload a supported file.
- Preview identifies row-level errors, duplicate lines/references, unknown products, and invalid units without changing operational data.
- The user must explicitly confirm a valid preview before import.
- Repeating an import with the same client reference cannot create duplicate ASNs or receipts.
- The import result identifies accepted, rejected, and duplicate records.

### US-007 — Track ASN lifecycle and expected arrivals (P1)

**As a receiving supervisor,** I want to see upcoming ASNs and their status so that I can plan dock and labour capacity.

**Acceptance criteria**

- Authorized users can filter and sort ASNs by client, facility, arrival window, sender, and lifecycle status.
- The lifecycle distinguishes draft/submitted, validated/expected, receiving, exception review, and closed or cancelled states.
- Invalid status transitions are rejected and recorded.
- Late, cancelled, and incomplete ASNs are visibly distinguishable from expected arrivals.

### US-008 — Receive goods against an ASN (P1)

**As a warehouse receiver,** I want to scan an ASN, SSCC, or product and enter actual quantities so that received stock is recorded accurately.

**Acceptance criteria**

- The receiver can identify an expected shipment and record actual quantities against its lines.
- The workflow supports partial receipts and more than one receipt against an ASN where permitted.
- The receiver can record accepted, damaged, short, over, and unknown goods without overwriting the expected quantities.
- Confirming a receipt creates traceable receipt and inventory movement records exactly once.
- A retry after a network or client error cannot double-post a confirmed receipt.

### US-009 — Review receiving discrepancies (P1)

**As a receiving supervisor,** I want discrepancies placed into an exception workflow so that they are reviewed before they affect available stock or client commitments.

**Acceptance criteria**

- Short, over, damaged, unknown, and identifier-mismatch quantities are shown with expected and actual values.
- A supervisor can resolve an exception using an authorized disposition such as accept, quarantine, reject, or request client decision.
- Resolutions record the user, time, reason, and affected quantities.
- Quarantined or unresolved goods are not included in available-to-promise stock.
- Client-specific tolerance rules are applied and the decision is visible in the exception history.

### US-010 — Print and scan logistics-unit labels (P1)

**As a warehouse operator,** I want to identify cartons and pallets with scannable logistics labels so that handling units can be received and traced reliably.

**Acceptance criteria**

- The system can associate a handling unit with an ASN, client, contents, and an SSCC when one is supplied or generated according to an approved identifier policy.
- Labels contain the configured human-readable identifiers and machine-readable barcode.
- Scanning a label resolves only a handling unit the user is authorized to access.
- Duplicate or malformed identifiers are rejected with an actionable error.
- Label format and identifier allocation rules are configurable and are not represented as GS1-certified without formal validation.

## Epic 3: Inventory execution and traceability

### US-011 — Put away received stock (P1)

**As a warehouse operator,** I want to move received goods to a suitable storage location so that stock is findable and available for fulfilment.

**Acceptance criteria**

- The workflow proposes or accepts a destination location subject to facility, capacity, product, and client restrictions.
- The operator scans or confirms the source handling unit and destination location.
- A completed putaway records the movement and updates location-level stock atomically.
- A failed or repeated request cannot duplicate stock or lose the source balance.
- Quarantined stock cannot be put away into ordinary available storage unless an authorized release occurs.

### US-012 — Track lots, serials, and expiry (P1)

**As a client,** I want stock tracked by the identifiers relevant to my products so that I can trace and control it.

**Acceptance criteria**

- Client/product configuration specifies whether lot, serial, expiry, or production date is required.
- Receiving validates the required identifiers and their formats.
- Stock movements preserve lot/serial and date attributes from receipt through dispatch, adjustment, count, and return.
- Users can trace a lot or serial to its receipt, current stock, movements, and outbound orders.
- Expired or held stock is not allocated as available.

### US-013 — Allocate and replenish stock for picking (P1)

**As a fulfilment supervisor,** I want orders allocated using configurable stock rules so that pickers receive reliable work.

**Acceptance criteria**

- Allocation respects client ownership, facility, stock status, reservations, and any configured lot/expiry rules.
- Insufficient stock is reported without creating a reservation greater than eligible available stock.
- Authorized users can release or reallocate stock with an auditable reason.
- Replenishment work can be created from defined pick-face minimums and source stock.

### US-014 — Complete a cycle count without exposing expected quantity (P1)

**As a warehouse operator,** I want to count assigned locations without seeing expected stock so that the physical count is independent.

**Acceptance criteria**

- The operator can scan a location and product identifier and submit counted quantities.
- Blind-count permissions do not expose expected quantities to the counter before submission.
- Empty locations require explicit confirmation.
- Changed or newly created stock since the count snapshot is detected before reconciliation.
- Variances follow the configured recount and approval process; approved adjustments create auditable inventory movements.

## Epic 4: E-commerce fulfilment and returns

### US-015 — Import or receive an outbound order (P1)

**As a client,** I want to submit an order through the portal, API, or validated file so that the warehouse can fulfil it.

**Acceptance criteria**

- An order includes a client-unique reference, ship-to details, requested items and quantities, service level, and requested ship date where applicable.
- Duplicate client references are idempotent and do not create duplicate shipments or allocations.
- Invalid products, addresses, quantities, and unauthorized facility requests are rejected with clear errors.
- Accepted orders have a visible lifecycle and can be cancelled only under permitted conditions.

### US-016 — Pick, pack, and verify an order (P1)

**As a warehouse operator,** I want guided pick and pack tasks with scan verification so that the right items and quantities are shipped.

**Acceptance criteria**

- Pick tasks identify the order, location, product, quantity, and required lot/serial constraints.
- Scans detect wrong product, location, lot/serial, or quantity and prevent silent confirmation.
- Packing confirms the packed contents and can record packages and dimensions where required.
- Short picks create a reviewable exception and do not falsely mark an order fully fulfilled.
- Completion updates reservations and stock through auditable movements.

### US-017 — Dispatch and track shipments (P1)

**As a fulfilment operator,** I want to confirm dispatch and record carrier tracking so that clients and recipients can follow shipments.

**Acceptance criteria**

- Dispatch records shipment date/time, packages, carrier/service, and tracking reference when available.
- The order is not marked dispatched until required verification and stock updates succeed.
- Carrier events can be recorded through a defined integration or manually with source and timestamp.
- Client users can see only their own shipment status and tracking references.
- Failed or repeated carrier callbacks cannot duplicate dispatch or shipment events.

### US-018 — Process returns and disposition (P2)

**As a returns operator,** I want to inspect returned goods and choose a disposition so that unverified goods do not re-enter sellable stock.

**Acceptance criteria**

- A return is linked to an outbound order or recorded with an explicit reason when no link exists.
- Returned quantities are inspected and assigned a disposition such as restock, quarantine, repair, or disposal.
- Only authorized dispositions can increase available stock.
- Return decisions, condition notes, and stock movements are auditable and visible to the owning client.

### US-019 — Handle cash-on-delivery and delivery exceptions (P2)

**As a client,** I want delivery and cash-on-delivery outcomes recorded so that failed deliveries and collections can be reconciled.

**Acceptance criteria**

- COD amount and currency are recorded against the shipment only when the client and carrier workflow supports them.
- Delivery attempts, failure reasons, collection status, and settlement references are recorded as distinct events.
- COD collection values are not treated as settled revenue until reconciled.
- Authorized users can report outstanding collections and failed-delivery returns by client and period.

## Epic 5: HS classification and trade-document readiness

### US-020 — Maintain jurisdiction-specific commodity classifications (P2)

**As a trade-data administrator,** I want product classifications stored by jurisdiction and effective period so that teams do not assume one HS code applies everywhere.

**Acceptance criteria**

- A product can have separate classification records by jurisdiction, code-system version, and effective dates.
- A record includes code, goods description, origin where relevant, source/reference, review status, and reviewer history.
- The system validates code shape against configured reference data but does not claim that shape validation proves legal correctness.
- Expired or superseded classification records remain in history and are not silently applied to new transactions.
- The UI clearly identifies unreviewed classifications and does not present suggestions as official determinations.

### US-021 — Assemble a broker-ready shipment document pack (P2)

**As an export or import coordinator,** I want shipment and product data assembled into a reviewable document pack so that I can provide consistent information to a customs broker.

**Acceptance criteria**

- The pack can include shipment parties, item descriptions, quantities, origin and classification references when maintained, and linked supporting documents.
- Missing required configured data is listed before export.
- The pack is versioned and records who generated it and which source data was used.
- The feature explicitly does not submit a customs declaration or represent that customs clearance has been obtained.

### US-022 — Configure country-specific operating settings (P2)

**As a platform administrator,** I want country-specific settings maintained separately from core warehouse logic so that new GCC markets can be added without unsafe code assumptions.

**Acceptance criteria**

- Each facility can configure supported language, time zone, currency, address/contact formats, and document templates.
- Settings are scoped and validated rather than inferred from a user’s browser locale.
- A setting change does not rewrite historical transaction values or timestamps.
- Country-specific rules are enabled only after their source, owner, and effective date are recorded.

## Epic 6: Client portal, reporting, and 3PL billing

### US-023 — Give clients a self-service operations portal (P1)

**As a 3PL client user,** I want to see my inventory and operational work in one portal so that I can manage and monitor my account.

**Acceptance criteria**

- A client user can view authorized inventory, ASNs, receipts, orders, shipments, exceptions, and documents.
- Client users can submit supported ASNs and orders and see validation results.
- Every list, detail, search, report, and download is restricted to that user's client permissions.
- Portal actions and downloads are audited.

### US-024 — Report inventory and service performance (P1)

**As a 3PL client,** I want reliable reports for inventory and warehouse activity so that I can reconcile operations with my records.

**Acceptance criteria**

- Reports can be filtered by client, facility, date range, product, and supported transaction status.
- Reports distinguish on-hand, allocated, held, and available stock according to documented definitions.
- Exported records use the same permission checks and filters as the on-screen report.
- Report totals can be traced to underlying movements or transactions.

### US-025 — Record billable warehouse events (P2)

**As a 3PL finance user,** I want operational events captured as potential billable services so that client charges can be reviewed against contracts.

**Acceptance criteria**

- Configurable event types can include receiving, storage, picks, packing, returns, and agreed value-added services.
- Each candidate charge links to its client, source operational event, event time, quantity/unit, and applicable rate reference.
- Reprocessing an operational event does not create duplicate candidate charges.
- Charges remain reviewable and adjustable by authorized users with a reason and audit trail.

### US-026 — Produce a client charge summary (P2)

**As a 3PL finance user,** I want to review client charges for a billing period and export a summary so that I can prepare an invoice.

**Acceptance criteria**

- Rate cards can be versioned with effective dates and client scope.
- A charge run identifies missing rates, disputed events, and adjustments before it is finalized.
- Finalized summaries preserve the rate version and source events used.
- The first release produces a reviewable export; it does not claim to replace accounting or tax invoicing requirements.

## Epic 7: Integrations, localization, and operational resilience

### US-027 — Integrate client and commerce systems through APIs (P2)

**As an integration administrator,** I want documented, authenticated interfaces for orders, ASNs, inventory, and shipment updates so that client systems can exchange data safely.

**Acceptance criteria**

- Integration credentials are scoped, revocable, and restricted to approved clients and operations.
- Requests are validated, rate-limited, and auditable without logging secrets.
- Create/update endpoints support idempotency so retries do not duplicate business transactions.
- Integration errors are observable and can be retried safely without creating duplicate effects.

### US-028 — Support EDI messages such as DESADV (P3)

**As an integration partner,** I want agreed EDI messages mapped into the WMS so that ASN exchanges can be automated with trading partners.

**Acceptance criteria**

- The supported message version, partner profile, required segments, identifiers, and acknowledgements are agreed and documented before implementation.
- Incoming messages are validated and mapped to the internal ASN model with a durable source reference.
- Invalid messages produce actionable rejection/acknowledgement details without creating partial operational records.
- Duplicate messages are detected and safe to replay.

### US-029 — Use English and Arabic operational screens (P2)

**As a warehouse user in Kuwait,** I want supported workflows in English or Arabic so that staff can work in their preferred language.

**Acceptance criteria**

- The user can choose a supported language and the choice persists across sessions.
- Arabic screens apply right-to-left layout where appropriate; numbers, identifiers, and barcode values remain unambiguous.
- Operational statuses and validation errors are translated consistently for the supported workflows.
- Generated customer documents use the configured language and layout without altering stored identifiers.

### US-030 — Operate through temporary connectivity failures (P3)

**As a handheld operator,** I want safe recovery from intermittent network loss so that warehouse work is not lost or double-posted.

**Acceptance criteria**

- The UI clearly distinguishes unsent, pending, accepted, and failed actions.
- Retried submissions use idempotency keys and show the server-confirmed result.
- Any offline queue has defined data expiry, user/device scope, and conflict handling.
- The system does not report a stock change as complete until the server confirms it.

## Cross-cutting acceptance requirements

These apply to all stories that create or change operational records:

- Every business record is associated with its owning client and, where applicable, facility.
- Authorization is enforced by the API, not only hidden in the UI.
- Important state changes record actor, timestamp, source, and reason where appropriate.
- Inventory changes are transactional, traceable, and safe against retries and concurrent updates.
- Users receive explicit validation and permission errors; failures must not look like successful operations.
- Tests cover normal, invalid, duplicate/retry, unauthorized, and concurrency-sensitive cases.
- Personal, commercial, and integration-secret data is not unnecessarily exposed in logs or exports.

## Suggested delivery order for review

1. **Foundation:** US-001 through US-003 (client model, membership, isolation).
2. **Pilot receiving:** US-004 through US-010 (client rules, ASN, receiving, exceptions, labels).
3. **Pilot execution:** US-011 through US-017 and US-023/US-024 (putaway, traceability, fulfilment, portal, reports).
4. **Commercial operations:** US-018, US-019, US-025, and US-026 (returns, COD, billable events, charge summaries).
5. **Trade and regional expansion:** US-020 through US-022 and US-027 through US-030 (classification references, broker pack, country settings, integrations, Arabic coverage, offline resilience).

The order is a proposal, not a fixed commitment. In particular, choose the first pilot client's order channels, carriers, product categories, and ASN format before estimating integration or compliance work.

## Decisions requested during review

- Is the first pilot an ambient-goods 3PL, or should a regulated category be in scope from the start?
- Which client submission methods are essential for the pilot: portal, CSV, API, or EDI?
- Which order sources and carriers need to be supported first?
- Should each client have a dedicated inventory catalogue, or may clients share product definitions while retaining separate ownership and stock?
- Which Kuwait-specific trade and document requirements should be verified with a customs broker before building?
- Should COD and Arabic warehouse documents be pilot requirements or follow-up work?
