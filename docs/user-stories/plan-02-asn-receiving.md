# Plan 2 — Client rules, ASN, and inbound receiving

**Priority:** P1 pilot  
**Stories:** US-004–US-010  
**Depends on:** Plan 1 client and facility authorization.

**Implementation status:** Core ASN, SSCC label, receiving-discrepancy, and receipt workflows are present. Receipt confirmation now requires a request UUID, stores a canonical payload hash, serializes retries per inbound order, returns current order state for an identical retry, and rejects reuse of a request ID with changed details (HTTP 409). The migration and receipt replay/conflict tests pass. The response is the current inbound state rather than a historical response snapshot. Client-review exceptions are not a complete client decision workflow, and configurable receiving tolerances/rules plus full ASN lifecycle acceptance testing remain outstanding. Do not treat the pilot gate below as passed.

## US-004 — Configure client operating rules

**As a 3PL administrator,** I want client-specific receiving and fulfilment rules so shared facilities can honor each contract.

- Administrators configure receipt tolerances, allowed units, lot/expiry requirements, and handling rules per client.
- Validation uses the correct client's active rules and identifies the rule that failed.
- Rule changes are authorized, effective-dated where appropriate, and auditable.
- Updating defaults does not silently overwrite existing explicit client configuration.

## US-005 — Submit an ASN

**As a client or supplier,** I want to submit an advance shipment notice before goods arrive so receiving can be planned against expected goods.

- An ASN identifies client, destination facility, sender, client reference, expected arrival, and product lines with expected quantities and units.
- Lines may include product identifiers, lot/serial, expiry/production date, handling-unit hierarchy, and SSCC.
- The API validates access, required fields, known product identifiers, and quantities before accepting the ASN.
- Accepted submissions return a stable reference; invalid submissions create no partial ASN.

## US-006 — Import ASNs using a validated template

**As a client operator,** I want a template-based ASN import so I can submit shipments without re-keying every line.

- A versioned template is downloadable and accepted only for authorized clients.
- Preview reports row-level errors, duplicate references, unknown products, and invalid units without writing operational records.
- Import requires explicit confirmation after a valid preview.
- Retries with the same client reference do not create duplicate ASNs or receipts.

## US-007 — Track ASN lifecycle and expected arrivals

**As a receiving supervisor,** I want to see upcoming ASNs and their status so I can plan dock and labour capacity.

- Users can filter by client, facility, arrival window, sender, and lifecycle state.
- Lifecycle covers submitted/validated, expected, receiving, exception review, and closed or cancelled.
- Invalid transitions are rejected and audited; late, cancelled, and incomplete ASNs are distinguishable.

## US-008 — Receive goods against an ASN

**As a warehouse receiver,** I want to scan an ASN, SSCC, or product and enter actual quantities so receipt is accurate.

- Receivers record actual quantities against expected lines, including partial receipts and permitted multiple receipts.
- Accepted, short, over, damaged, and unknown goods remain distinguishable from expected quantities.
- Confirmation creates receipt and stock-movement records exactly once, including on request retry.

## US-009 — Review receiving discrepancies

**As a receiving supervisor,** I want discrepancies routed to exception review so they do not silently affect available stock.

- Short, over, damaged, unknown, and identifier-mismatch quantities show expected and actual values.
- Authorized resolution supports accept, quarantine, reject, or request-client-decision dispositions.
- Resolution records actor, time, reason, and quantity; unresolved or quarantined stock is unavailable.
- Client tolerance rules are applied and visible in exception history.

## US-010 — Print and scan logistics-unit labels

**As a warehouse operator,** I want scannable carton and pallet labels so handling units can be received and traced.

- A handling unit links to ASN, client, contents, and an SSCC when supplied or generated under an approved policy.
- Labels show configured human-readable identifiers and a machine-readable barcode.
- Unauthorized scans and duplicate/malformed identifiers are rejected.
- Do not claim GS1 certification without formal verification.

## Pilot gate

Before pilot use, prove duplicate submissions are safe, receipts are auditable, unresolved goods stay unavailable, and a client cannot submit or view another client's ASN.
