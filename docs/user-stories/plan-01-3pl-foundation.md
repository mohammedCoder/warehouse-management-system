# Plan 1 — 3PL client and access foundation

**Priority:** P0 foundation  
**Stories:** US-001–US-003  
**Status:** Implemented and deployed locally on 2026-12-22.  
**Depends on:** Existing customer accounts and authentication.  
**Outcome:** Client lifecycle and explicit, enforceable client/facility access without losing existing data.

## US-001 — Create and manage client accounts

**As a 3PL administrator,** I want to create and maintain client accounts so that each customer has a defined identity and operational configuration.

**Acceptance criteria**

- An administrator can create, edit, activate, and deactivate a client with a unique client code.
- Client data includes name, contact details, default time zone, supported facilities, and status.
- Deactivated clients cannot submit new operational work; historical records remain available to authorized users.
- Client configuration changes are auditable.

## US-002 — Assign users to clients and facilities

**As a 3PL administrator,** I want to assign users to specific clients and warehouses so that staff access is limited to their responsibilities.

**Acceptance criteria**

- Administrators can grant and revoke client and facility access.
- Staff operational access is distinct from administrator configuration and approval access.
- Unauthorized users cannot view or change records through API endpoints, direct identifiers, exports, or UI workflows.
- Permission changes take effect on subsequent requests and are auditable.

## US-003 — Isolate records between clients

**As a 3PL client,** I want my inventory and operational records isolated from other clients so that my commercial and stock data remains private.

**Acceptance criteria**

- Client-owned products, inventory, receipts, orders, count tasks, movements, documents, reports, and exports are scoped to the authorized client.
- Cross-client record access is denied without revealing whether the requested record exists.
- Automated tests cover list, read, create, update, delete, export, and cross-client references.
- Background or integration workflows enforce the same client scope as interactive requests.

## Implementation notes and review boundary

- The current `CustomerAccount` is the proposed client entity; keep its identity stable to avoid breaking existing product and order ownership.
- Preserve existing warehouse memberships and existing account access through a deliberate data migration. Do not silently grant newly created operators access to every client.
- Decide whether administrator access is global or should also be assignable before production onboarding.
- Do not begin ASN/customer-specific workflows until tenant isolation tests pass.
- The foundation now stores client time zones and enabled facilities, supports administrator-managed staff client/facility assignments, and enforces those scopes on operational APIs, reports, cycle counts, and exports.
- Existing records were preserved. The migration backfills facility access from historical inventory and order activity and preserves existing operator client visibility.
- Automated tests verify client/facility filtering, denied cross-scope access, report/export scoping, reassignment, and inactive-client portal login rejection.
