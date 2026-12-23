# WMS Developer Runbook

This document is for developers and operators taking responsibility for the Warehouse Management System. It covers the repository, request flow, setup, test/migration procedures, common incidents, and production boundaries.

## 1. What the application does

The WMS provides:

- Administration of warehouses, locations, customers, facilities, products, and inventory
- Staff/operator access restricted by warehouse and customer assignments
- Customer users restricted to their own stock, catalog, and outbound orders
- Blind cycle counts, recount/reconciliation, barcode scan entry, and stock movements
- Inbound receipts, ASN/SSCC receipts, putaway, discrepancies, and allocation/picking
- Dispatch, delivery events, returns, COD data, billing review, reports, and audit records
- CSV imports, XLSX/PDF exports, integration credentials, and integration API scopes
- English/Arabic UI translation and RTL behavior

The main implementation is in one FastAPI service and one React application. It is not a collection of independently deployable microservices.

## 2. Architecture and data flow

```text
React SPA
  -> Nginx
     -> /api/v1/*  -> FastAPI routers -> SQLAlchemy -> PostgreSQL
     -> /health/*   -> FastAPI health checks
     -> /*          -> SPA index.html fallback
```

Key backend entry points:

- `backend/app/main.py`: FastAPI app, CORS, origin mutation protection, routers, health endpoints
- `backend/app/api/v1/workflows.py`: authentication, tenant setup, core warehouse workflows, integrations, portal, and reports
- `backend/app/api/v1/cycle_counts.py`: cycle-count lifecycle
- `backend/app/api/v1/bulk.py`: CSV/XLSX/PDF, labels, imports, and bulk location generation
- `backend/app/api/deps.py`: cookie lookup and role/tenant authorization
- `backend/app/models/__init__.py`: SQLAlchemy entities
- `backend/app/services/`: document/import/export helpers
- `backend/alembic/versions/`: migration chain

Key frontend entry points:

- `frontend/src/App.tsx`: route guards and role-based redirects
- `frontend/src/api/client.ts`: shared fetch wrapper, cookie credentials, API errors, and offline queue integration
- `frontend/src/auth/AuthContext.tsx`: `/auth/me`, login, and logout state
- `frontend/src/offline/`: user-bound IndexedDB write queue
- `frontend/src/pages/`: feature screens
- `frontend/src/i18n/LocaleContext.tsx`: locale and document direction

## 3. Prerequisites

### Recommended local setup

- macOS, Linux, or Windows with Docker Desktop
- Docker Compose v2
- 8 GB RAM or more
- Open web port (default `8080`)
- Node.js 22+ only for direct frontend commands
- Python 3.12 only for direct backend development

The Docker runtime uses PostgreSQL 17 and Python 3.12. Use Docker for the canonical database and migration behavior.

## 4. Environment configuration

Create the root `.env` from the checked-in template:

```bash
cp .env.example .env
```

| Variable | Required | Purpose |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | Yes | PostgreSQL password used by the database and API |
| `JWT_SECRET_KEY` | Yes | Application secret material used for settings validation; minimum 32 characters |
| `WMS_WEB_PORT` | No | Nginx host port, default `8080` |
| `SESSION_COOKIE_SECURE` | No | Set `true` behind HTTPS, default `false` |
| `ENVIRONMENT` | No | `development`, `test`, or `production`; controls demo seed |

Generate separate random values:

```bash
openssl rand -hex 32
openssl rand -base64 48
```

Never commit `.env` or backend `.env`. The repository `.gitignore` excludes both. Each environment must use a unique database password and secret.

API settings in `backend/app/core/config.py` also accept:

| Variable | Default |
| --- | --- |
| `DATABASE_URL` | No default; required |
| `APP_NAME` | `Warehouse Management System` |
| `API_V1_PREFIX` | `/api/v1` |
| `SESSION_COOKIE_NAME` | `wms_session` |
| `SESSION_TTL_HOURS` | `12` |
| `CORS_ORIGINS` | Vite development origins |

## 5. Start the complete application

```bash
cp .env.example .env
# Edit POSTGRES_PASSWORD and JWT_SECRET_KEY.
docker compose up --build -d
docker compose ps
```

Compose provides:

- `db`: PostgreSQL 17 with persistent `postgres_data`
- `api`: Alembic upgrade followed by two Uvicorn workers
- `web`: built React assets served by Nginx
- `test`: test-only profile

Wait for readiness:

```bash
curl --fail http://localhost:8080/health
curl --fail http://localhost:8080/health/ready
docker compose exec api alembic current
```

Open:

- Application: <http://localhost:8080>
- OpenAPI: <http://localhost:8080/api/docs>
- ReDoc: <http://localhost:8080/api/redoc>
- OpenAPI JSON: <http://localhost:8080/api/openapi.json>

## 6. Bootstrap an administrator

Choose a real email and a password of at least 12 characters:

```bash
docker compose exec api python -m app.cli bootstrap-admin
```

The command is interactive and never accepts a password on the command line or places one in logs. Create operator and customer portal users through the Team and Customers screens after login.

For a repeatable development dataset:

```bash
docker compose exec api python -m app.cli seed-demo --confirm-demo-data
```

This works only when `ENVIRONMENT=development` and does not reset existing data. It uses an existing administrator for audit attribution and does not create login accounts or sessions.

## 7. Direct frontend development

```bash
npm ci
npm run typecheck
npm run build
npm run dev
```

Vite normally listens on <http://localhost:5173>. The current Vite configuration does not proxy `/api` or `/health`; keep a Compose stack running and use port `8080`, or configure an environment-specific proxy before using the Vite server as the UI host.

The browser API client sends relative `/api/v1` requests and includes cookies. This is why Nginx or a configured proxy must route those paths to FastAPI.

## 8. Direct backend development

The canonical Docker database may be used by a host API if a PostgreSQL port and matching network settings are configured. Otherwise, run PostgreSQL locally and set `DATABASE_URL`.

Example with a local PostgreSQL database:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-test.txt

cat > .env <<'EOF'
DATABASE_URL=postgresql+psycopg://wms_app:CHANGE_ME@localhost:5432/wms
JWT_SECRET_KEY=CHANGE_ME_TO_A_RANDOM_SECRET_AT_LEAST_32_CHARS
SESSION_COOKIE_SECURE=false
CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]
ENVIRONMENT=development
EOF

alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Do not use the example secret in a shared environment. The backend reads `backend/.env` when launched from `backend/`; exported shell variables take precedence.

## 9. Authentication and authorization

### Session authentication

1. `POST /api/v1/auth/login` validates Argon2 credentials.
2. The server stores only a SHA-256 hash of an opaque session token.
3. The raw token is returned to the browser in an HttpOnly `wms_session` cookie.
4. `GET /api/v1/auth/me` validates the cookie and active user state.
5. Logout revokes the session record.

Session expiry is controlled by `SESSION_TTL_HOURS`, with a supported range of 1 to 168 hours.

### Roles

- `admin`: administrative setup and cross-tenant visibility
- `operator`: warehouse/customer operations limited by memberships
- `customer`: customer portal only

Authorization is enforced again in the backend; frontend route guards are not security boundaries.

### Tenant scope

Operators receive access through:

- `WarehouseMember`: warehouse access
- `CustomerMembership`: customer access
- `CustomerFacility`: customer enabled at a warehouse

An operator action normally requires both relevant customer and warehouse membership/facility access. Administrators bypass membership filters. Customer users are limited to their own `customer_id`.

### Audit trail

Business mutations add `AuditLog` records with actor, entity, action, optional JSON changes, IP, and user-agent. Audit data is exposed only to administrators.

## 10. Core domain model

The database center consists of:

- Organizations: `Warehouse`, `WarehouseMember`, `Location`
- Customers: `CustomerAccount`, `CustomerMembership`, `CustomerFacility`
- Catalog: `Product`, `ProductClassification`
- Stock: `InventoryItem`, `InventoryMovement`, `InventoryAdjustment`
- Receiving: `InboundOrder`, `InboundLine`, `InboundException`, `InboundReceiptEvent`, `LogisticUnit`
- Fulfillment: `OutboundOrder`, `OutboundLine`, `OutboundAllocation`, `OutboundPickScanEvent`, `DeliveryEvent`
- Returns: `ReturnOrder`, `ReturnLine`
- Counting: `CycleCountTask`, `CycleCountLocation`, `CycleCountLine`
- Billing/trade: `BillingRate`, `BillableEvent`, `BillingRun`, `BillingRunLine`, `CountrySetting`
- Security: `User`, `UserSession`, `IntegrationCredential`

Inventory availability is represented as on-hand less allocated quantity. Receiving and reconciliation create stock and movement/audit effects. Outbound allocation and picking use server-side checks; do not implement availability solely in the UI.

## 11. API conventions

- Version: `/api/v1`
- Session: HttpOnly cookie
- Integration: `X-WMS-API-Key: wms_live_...`
- Mutation protection: browser-origin `Origin` must match configured CORS origins
- Validation: Pydantic 422 responses
- Documentation: `/api/docs`, `/api/redoc`, `/api/openapi.json`
- Health: `/health`, `/health/ready`, `/health/db`

Integration keys are SHA-256 hashed, scoped, revocable, optionally expiring, and rate-limited per key. Integration authentication is separate from the browser session.

Idempotent writes:

- Receipt: `request_id` plus payload hash
- Pick scan: request key plus server-side events
- Offline queue: unique action ID and replay behavior

Retrying an identical payload is safe; changing the payload under the same idempotency key is rejected.

## 12. Test strategy

The test suite uses `sqlite://` and should not alter Compose PostgreSQL data.

```bash
docker compose --profile test run --build --rm test
```

Equivalent native command:

```bash
cd backend
source .venv/bin/activate
pytest -q tests
```

Native tests require `backend/tests/conftest.py` to set the test environment before imports. Direct pytest should therefore run from `backend/`.

Tests cover login/role restrictions, receiving, insufficient stock, allocation, picking retry/conflict behavior, dispatch, stock balance updates, audit history, and portal isolation.

Before a pull request:

```bash
npm run typecheck
npm run build
docker compose --profile test run --build --rm test
git diff --check
```

## 13. Database migrations

Docker API startup runs:

```bash
alembic upgrade head
```

before starting Uvicorn. For a migration change:

```bash
cd backend
alembic revision --autogenerate -m "describe change"
# Review the generated file manually; autogenerate does not prove correctness.
alembic upgrade head
alembic current
alembic history
```

Migration files are ordered in `backend/alembic/versions/`. The current migration head is `20261229_receipt_rate_limits`.

Use disposable databases for migration development. Never start a change by modifying an applied migration in place unless the migration is demonstrably not deployed. Back up before applying migrations to an existing database.

## 14. Operations

### Daily and lifecycle commands

```bash
docker compose ps
docker compose logs --tail=200 api
docker compose logs -f api
docker compose exec api alembic current
docker compose down
docker compose down -v              # destructive: deletes postgres_data
```

### Database backup

```bash
docker compose exec -T db pg_dump -U wms_app -d wms -Fc \
  > "wms-before-change-$(date +%Y%m%d-%H%M%S).dump"
ls -lh *.dump
```

Verify each backup is non-empty and test restore independently. Store production dumps in encrypted controlled storage, not in the Git repository or application container.

### Database restore

Restore should be rehearsed before release. A representative restore sequence is:

```bash
docker compose down
docker compose up -d db
docker compose exec -T db pg_restore -U wms_app -d wms --clean --if-exists \
  < /secure/path/wms-backup.dump
docker compose up -d api web
```

Adjust according to database naming and restore ownership. Never run a restore concurrently with a live API writer.

### Upgrade

1. Confirm the commit and test result.
2. Back up PostgreSQL.
3. Run migrations with application traffic still controlled.
4. Start or deploy the new API/web images.
5. Verify health and auth.
6. Verify a read and one reversible operational workflow.
7. Stop/rollback only through a documented deployment procedure.

Do not remove the `postgres_data` volume during upgrades.

## 15. Troubleshooting

### Web page loads but API calls fail

1. `docker compose ps`
2. `docker compose logs --tail=200 api web`
3. Confirm `/health/ready`
4. Confirm Nginx can reach the `api` service
5. Confirm browser cookies and CORS origin

### API container is unhealthy

```bash
docker compose logs --tail=300 db api
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read())"
```

Common causes: database is not ready, migration failed, `DATABASE_URL` credentials mismatch, or `JWT_SECRET_KEY` is shorter than 32 characters.

### Database password or secret changed

Stop or recreate the affected Compose services and confirm `.env` values:

```bash
docker compose config
docker compose up -d --force-recreate api db
```

Changing `POSTGRES_PASSWORD` does not automatically update an already initialized PostgreSQL volume password. Update the database password or recreate the volume only in a controlled disposable environment.

### Migration fails

```bash
docker compose logs --tail=300 api
docker compose exec api alembic current
docker compose exec api alembic history
```

Restore a backup or create a reviewed corrective migration. Do not edit the database manually outside a migration unless it is an emergency and the change is later captured.

### Cannot log in

- Confirm account `is_active`
- Confirm customer accounts are active for customer users
- Confirm exact email and password
- Confirm API cookie is not blocked
- For HTTP local testing, `SESSION_COOKIE_SECURE=false`
- For HTTPS, `SESSION_COOKIE_SECURE=true`

### 403 or missing records

Check:

- User role
- `WarehouseMember`
- `CustomerMembership`
- `CustomerFacility`
- Customer/account and warehouse active flags

Do not grant broad administrator role solely to work around missing membership assignments.

### Offline writes remain queued

Check browser IndexedDB, network state, signed-in actor, queue expiry, and `/health/ready`. The queue is limited to receiving, pick-scan, and cycle-count line updates. API responses are never cached. A queued write is only considered server-confirmed after successful replay. The queue expires after 14 days and is not encrypted by the application.

### Port 8080 is occupied

Set `WMS_WEB_PORT` in `.env`, for example `8081`, then recreate:

```bash
docker compose up -d --force-recreate web
```

## 16. Data and operational features

### Imports

- Products/import opening inventory are admin-only
- CSV preview is separate from commit
- Import limits include size and row limits
- Existing stock keys are rejected for opening-inventory import
- Imports should create audit records and remain atomic

### Exports

- XLSX and PDF exports are staff endpoints
- Narrow inventory searches if a row limit is reached
- Billing exports are operational review aids

### Cycle counts

- Blind counts hide expected quantities
- Empty locations require explicit confirmation
- A recount is required for variance locations
- Reconciliation is blocked if stock changed or allocations exceed count

### Receiving and outbound

- Receipt UUID retries are payload-sensitive
- Pick scans use request-level retry protection
- Reconciliation and mutations create inventory movements and audit records

## 17. Deployment checklist

The Compose stack is local/evaluation infrastructure. A public deployment requires:

- Managed or strictly operated PostgreSQL with private networking
- TLS termination and a trusted domain
- Secret manager or platform secret store
- Exact production CORS origins
- `ENVIRONMENT=production`
- `SESSION_COOKIE_SECURE=true`
- Automated encrypted backups and tested restore
- Controlled migration execution
- Central logs, metrics, error alerting, and uptime checks
- Container image registry and immutable release tags
- WAF/rate limiting, especially for integration APIs
- Backup/restore, disaster recovery, and rollback runbooks
- Managed-device and browser policy for offline workflows

Minimum release verification:

```bash
docker compose --profile test run --build --rm test
curl --fail https://your-domain/health/ready
```

Then verify login/logout, role restrictions, receiving, allocation/picking, audit records, and customer portal isolation in staging.

## 18. Security boundaries

- Do not commit secrets or database dumps
- Do not expose PostgreSQL or API containers directly to the internet
- Use HTTPS and secure cookies in production
- Replace local CORS origins
- Use strong unique database and session secrets
- Do not grant administrator role to bypass tenant setup
- Apply edge/global rate limiting and request size limits
- Restrict integration keys by scope and revoke unused keys
- Encrypt disks/backups and use managed-device controls for offline queue data
- Treat user-generated exports and server validation text as untrusted content

## 19. Change checklist

Before implementing:

1. Identify affected frontend routes, FastAPI endpoints, SQLAlchemy models, and migrations
2. Identify role and tenant scope
3. Identify idempotency, inventory movement, audit, and offline implications
4. Add focused tests

Before merging:

1. Update this runbook and README for setup or operational changes
2. Run TypeScript typecheck and frontend build
3. Run backend tests
4. Review migration SQL and downgrade/rollback behavior
5. Check for secrets and generated artifacts
6. Verify direct API and UI behavior

Before releasing:

1. Back up
2. Run migrations
3. Deploy immutable images
4. Verify readiness and login
5. Check audit and core inventory workflows
6. Confirm monitoring and rollback access
