# Warehouse Management System (WMS)

A full-stack 3PL/e-commerce warehouse application for customer-owned inventory, receiving, putaway, cycle counting, outbound fulfillment, returns, reporting, and customer portal access.

## Documentation

- [RUNBOOK.md](./RUNBOOK.md) - developer onboarding, architecture, local setup, operations, troubleshooting, and deployment
- [Runme.md](./Runme.md) - concise original Docker and deployment guide
- [USER_STORIES.md](./USER_STORIES.md) - proposed Kuwait-first backlog
- [docs/user-stories/](./docs/user-stories/) - implementation phases and acceptance gates

## Quick start

Requirements: Docker Desktop with Compose, and the ports selected for the web service (default `8080`).

```bash
cp .env.example .env
# Replace POSTGRES_PASSWORD and JWT_SECRET_KEY in .env.
docker compose up --build -d
docker compose ps
docker compose exec api python -m app.cli bootstrap-admin
curl http://localhost:8080/health/ready
```

Open <http://localhost:8080>, create/sign in as the bootstrap administrator, then continue with the setup and demo-seed instructions in [RUNBOOK.md](./RUNBOOK.md).

## Technology stack

| Area | Technology |
| --- | --- |
| Frontend | React 18, TypeScript 5, React Router 6, Vite 6, Tailwind CSS 3 |
| Backend | Python 3.12, FastAPI, Pydantic Settings, Uvicorn, SQLAlchemy 2 |
| Database | PostgreSQL 17, Alembic |
| Authentication | Argon2 password hashes, opaque revocable sessions, HttpOnly cookies |
| Runtime | Docker Compose, Nginx; rootless API image with two Uvicorn workers |
| Testing | Pytest, FastAPI TestClient, SQLite in-memory |

## Repository map

```text
backend/
  app/
    main.py                 FastAPI application, middleware, and health routes
    cli.py                  bootstrap-admin and seed-demo commands
    api/deps.py             Session authentication and staff/customer authorization
    api/v1/                REST workflows, bulk imports/exports, and cycle counts
    core/                   Environment settings and password/session security
    db/                     SQLAlchemy engine and request sessions
    models/                 35 database entities and relationships
    schemas/                Pydantic request/response payloads
    services/               CSV/XLSX/PDF generation and import helpers
  alembic/versions/         Ordered PostgreSQL migration chain
  tests/                    Backend workflow and authorization tests
frontend/src/
  App.tsx                   Route and role guards
  api/                      Fetch client and API data types
  auth/                     Browser session state
  offline/                  User-scoped IndexedDB queue and synchronization
  pages/                    Staff and customer-facing screens
  i18n/                     English/Arabic text and RTL state
nginx/default.conf          SPA fallback and `/api`/`/health` proxy
compose.yaml                Local database, API, web, and test services
Dockerfile.api              API/runtime/test stages
Dockerfile                  Frontend build and Nginx stage
```

## Implemented capabilities

- Role-based staff/customer access, warehouse/customer memberships, and audit history
- Warehouses, locations, customers, facilities, products, inventory, adjustments, and movements
- Blind cycle counts, recounts, reconciliation, barcode/SKU resolution, and A4 location labels
- Inbound orders, ASN/SSCC receipt, discrepancies, putaway, and idempotent pick scans
- Outbound allocation, dispatch, returns, delivery events, COD reconciliation, and customer portal isolation
- CSV imports and XLSX/PDF exports, effective-dated billing, trade classifications, and integration API keys
- English/Arabic UI support and Kuwait-first timezone defaults
- Restricted receiving/picking/cycle-count offline queueing with server-confirmed replay

## Request flow

```text
Browser -> Nginx (/api/v1, /health) -> FastAPI -> SQLAlchemy -> PostgreSQL
                                      |
                                      +-> Cookie session + role/access checks
                                      +-> AuditLog and inventory movements
```

The API uses `/api/v1` and exposes interactive documentation at `/api/docs`. Browser requests include the `wms_session` HttpOnly cookie. Operators are limited by warehouse and customer memberships; administrators bypass those membership filters.

## Development commands

```bash
npm ci
npm run typecheck
npm run build
docker compose --profile test run --build --rm test
docker compose logs -f api
docker compose exec api alembic current
```

## Deployment status and known boundaries

The checked-in Compose stack is for local evaluation, not a complete public-production platform. Before production use, review [RUNBOOK.md](./RUNBOOK.md) and supply managed PostgreSQL, TLS, secrets management, backups, monitoring, migrations, and incident procedures.

Not yet production-certified:

- Partner-specific EDI requires partner specifications and certification
- Offline queue contents are not encrypted by the application
- Offline sign-in/full-offline reload is unsupported
- Managed-device conflict resolution and device controls need operational hardening
- Arabic browser/device QA is still required
- Billing exports are operational review aids, not tax invoices
- Trade classifications require internal review and do not determine legal customs treatment
