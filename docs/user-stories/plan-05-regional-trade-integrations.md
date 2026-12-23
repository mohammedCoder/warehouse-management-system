# Plan 5 — Trade data, regional settings, integrations, and resilience

**Priority:** P2 growth / P3 discovery  
**Stories:** US-020–US-022, US-027–US-030  
**Depends on:** Plan 1 tenant boundaries. Integration work also depends on confirmed partner specifications.

**Implementation status:** Basic country settings, product origin/classification records, broker-review export, and client-scoped integration credentials/endpoints are implemented. Classifications remain unverified until internal review; the export does not file customs declarations. Integration keys now have an adjustable, database-atomic per-minute fixed-window limit (default 120 requests/minute, configurable from 1 to 10,000) and return HTTP 429 with `Retry-After`. Receipt retries and outbound pick scans have request-level idempotency.

The web app now includes an IndexedDB queue for only receipt, pick-scan, and cycle-count line updates, with user scoping, 14-day expiry, retry on reconnection, and pending/conflict/failed status. API responses are never cached. This is not a complete offline deployment: users must already be authenticated, local queue data is not encrypted by the app, and conflict correction/review UX is limited. Use managed, disk-encrypted devices and complete device/security review before operational rollout.

English/Arabic UI dictionaries, persisted language selection, RTL document direction, and identifier isolation are implemented across the current screens. Translation coverage is checked for literal translation calls; browser and native-device localization QA remains outstanding, and server-generated validation/error details may still be English. Partner-specific EDI is not implemented or certified: no partner, standard/version, mapping guide, code lists, or sanitized sample has been selected/provided. Do not infer a DESADV or X12 mapping. The discovery/review gates below remain mandatory.

## US-020 — Maintain jurisdiction-specific commodity classifications

**As a trade-data administrator,** I want classifications stored by jurisdiction and effective period so a code is not assumed to apply everywhere.

- Product records hold jurisdiction, code-system version, code, description, effective dates, source, status, and review history.
- Shape validation uses configured reference data but does not assert legal correctness.
- Superseded records remain historical; unreviewed values are clearly identified and never presented as official determinations.

## US-021 — Assemble a broker-ready document pack

**As an import/export coordinator,** I want shipment and product information assembled for broker review.

- The pack includes available shipment parties, goods, quantities, origin/classification references, and supporting documents.
- Configured required data gaps are reported before export.
- Generated packs retain source-data/version metadata and actor/time.
- This feature does not file customs declarations or claim customs clearance.

## US-022 — Configure country-specific operating settings

**As a platform administrator,** I want country settings isolated from core workflow logic so new markets can be added safely.

- Facilities can configure supported languages, time zones, currencies, contact/address formats, and document templates.
- Settings are validated and explicit rather than inferred from browser locale.
- Changes do not rewrite historical transaction values or timestamps.
- Country rules record their authoritative source, owner, and effective date.

## US-027 — Integrate client and commerce systems through APIs

**As an integration administrator,** I want documented, authenticated interfaces for orders, ASNs, stock, and shipment updates.

- Credentials are scoped, revocable, client-restricted, and never written to logs.
- Interfaces validate requests, apply per-key rate limits, and audit actions.
- Idempotency supports safe retries; failures are observable and safely replayable.

## US-028 — Support agreed EDI messages such as DESADV

**As an integration partner,** I want agreed EDI messages mapped into WMS workflows.

- Partner profile, message version, identifiers, required fields, and acknowledgements are agreed before implementation.
- Incoming messages map to the internal ASN format and retain source references.
- Invalid messages are rejected without partial operational records; duplicates are safe to replay.

## US-029 — Support English and Arabic workflows

**As a warehouse user in Kuwait,** I want supported workflows in English or Arabic.

- Language selection persists across sessions.
- Arabic uses appropriate RTL layout while identifiers and barcode values remain unambiguous.
- Supported statuses/errors are translated consistently.
- Configured-language documents preserve stored identifiers and values.

## US-030 — Recover safely from intermittent connectivity

**As a handheld operator,** I want safe recovery from network loss so work is not lost or double-posted.

- UI distinguishes unsent, pending, accepted, and failed actions.
- Supported retried writes use idempotency keys and show server-confirmed results.
- Offline queues define expiry, device/user scope, and conflict resolution.
- The UI never claims a stock change succeeded before server confirmation.

## Discovery and review gates

- Confirm Kuwait tariff data sources, licensing, customs-broker workflow, and applicable authority interfaces before building trade automation.
- Confirm each GCC country's rules and partner/carrier EDI/API specifications independently.
- Confirm whether offline scanning is required and what devices/security controls the pilot needs.
- Supply the chosen EDI partner, standard and version, partner implementation guide, code lists, acknowledgement rules, and sanitized message samples before adapter implementation or certification.
- Do not market regulated-sector compliance without separate validated requirements and evidence.
