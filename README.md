# Warehouse Management System

A multi-warehouse inventory and order-management application with customer-owned stock, customer portal isolation, and the initial foundation for staff client/facility access.

See [Runme.md](./Runme.md) for local setup, tests, and deployment guidance.
See [USER_STORIES.md](./USER_STORIES.md) for the proposed Kuwait-first 3PL and e-commerce product backlog, pending review.
See the [phase-specific user stories](./docs/user-stories/) for separate implementation plans.

## Technology stack

| Layer | Technologies | Responsibilities |
| --- | --- | --- |
| Web UI | React 18, TypeScript 5, React Router 6 | Login, role-aware navigation, warehouse, product, inventory, inbound/outbound, reporting, audit, and customer portal screens |
| UI styling/build | Tailwind CSS 3, PostCSS, Vite 6 | Styling, development server, type-checking, and optimized frontend build |
| API | Python 3.12, FastAPI, Pydantic Settings, Uvicorn | Versioned REST API, request validation, session authentication, authorization, and health endpoints |
| Data access | SQLAlchemy 2, Psycopg 3 | ORM models and PostgreSQL connectivity |
| Database/schema | PostgreSQL 17, Alembic | Durable application data and versioned database migrations |
| Authentication | Argon2 password hashing, opaque revocable sessions, HttpOnly cookies | Login/logout and protected staff/customer access |
| Containers | Docker, Docker Compose, Nginx | Local multi-service runtime and production-built static frontend with API reverse proxy |
| Tests | Pytest, FastAPI TestClient, SQLite in-memory | Isolated backend workflow and authorization integration test |

## Project structure

```text
.
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py              # Authentication/authorization dependencies
│   │   │   └── v1/                  # Versioned workflows, imports, and cycle counts
│   │   ├── core/                    # Settings and security helpers
│   │   ├── db/                      # SQLAlchemy base and database sessions
│   │   ├── models/                  # Persistent entities, client memberships, and relationships
│   │   ├── schemas/                 # API request/response validation
│   │   ├── services/                # CSV imports and XLSX/PDF generation
│   │   ├── demo_seed.py             # Idempotent development demo dataset
│   │   ├── cli.py                   # Admin bootstrap and optional demo seed
│   │   └── main.py                  # FastAPI app, middleware, health endpoints
│   ├── alembic/
│   │   └── versions/                # Versioned tenant, receiving, fulfillment, billing, and integration migrations
│   ├── tests/                       # Isolated API workflow tests
│   ├── requirements.txt             # Runtime Python dependencies
│   └── requirements-test.txt        # Test-only Python dependencies
├── frontend/
│   └── src/
│       ├── api/                     # Shared API client
│       ├── auth/                    # Browser session/auth state
│       ├── i18n/                    # English/Arabic translations, locale formatting, and RTL state
│       ├── offline/                 # User-scoped IndexedDB write queue and synchronization
│       ├── components/              # Shared UI, layout, and import preview
│       ├── pages/                   # Warehouse and customer-facing screens
│       ├── App.tsx                  # Routes and route protection
│       └── main.tsx                 # React entry point
├── nginx/
│   └── default.conf                # SPA fallback and API/health proxy routes
├── compose.yaml                    # Local DB, API, web, and test services
├── Dockerfile                      # Frontend build and Nginx runtime
├── Dockerfile.api                  # API runtime and isolated test image stages
├── .env.example                    # Local environment variable template
├── README.md                       # Stack and project structure
└── Runme.md                        # Local run and production deployment guide
```

## Main workflows

- Staff authentication, role-based access, and audit history.
- Client account lifecycle, enabled-facility configuration, and administrator-managed staff client/warehouse assignments. Operator APIs, exports, cycle counts, reports, and operational workflows enforce those assignments.
- Warehouses, locations, customers, and product catalog management.
- Blind cycle counts with scan entry, independent recounts, administrator reconciliation, and inventory version checks.
- A4 Code128 location labels and product SKU/UPC/EAN scan resolution for keyboard-wedge handheld scanners.
- Kuwait warehouse timezone defaults and English/Arabic RTL support across the current screens.
- Warehouse codes and preview-first, duplicate-safe bulk pallet-location generation.
- Admin-only CSV product and opening-inventory imports with templates, row validation, and audit records.
- Staff XLSX and PDF exports for products and inventory.
- Inventory adjustments, movements, and stock visibility.
- Inbound receiving that increases on-hand stock.
- ASN/SSCC receiving, discrepancy records, putaway, and scan-confirmed picking with idempotent retries.
- Receipt-level request IDs and payload checks prevent duplicate receipts; changed-payload reuse is rejected.
- Outbound allocation, shipment tracking, dispatch, returns, delivery outcomes, and COD reconciliation.
- Effective-dated billing-rate review and exports, plus jurisdictional product classifications and broker-review packs.
- Client-scoped integration credentials for supported order, ASN, stock, and shipment APIs.
- Adjustable per-integration-key fixed-window rate limits with `Retry-After` responses.
- Restricted offline queueing for receiving, pick scans, and cycle-count line updates; API responses are never cached.
- Dashboard and reports.
- Customer portal scoped to the authenticated customer's stock and orders.
- Development-only demo dataset command with linked sample records for the main workflows.
- Proposed phased delivery plans and reviewable acceptance criteria in [docs/user-stories/](./docs/user-stories/).

## Deployment status

The included Compose deployment is intended for local evaluation. It is not a turnkey public-production deployment. Review [Runme.md](./Runme.md) for production requirements and hardening steps before exposing the application externally.

The approved phased plans in [docs/user-stories/](./docs/user-stories/) track implemented scope and remaining pilot gates. Partner-specific EDI awaits a selected partner and specifications. Offline queue contents are not encrypted by the app, offline sign-in/reload is unsupported, and conflict resolution and managed-device controls need operational hardening. Arabic browser/device QA remains required, and server-generated validation details may still be English. Billing exports are operational review aids, not tax invoices; trade classifications require internal verification and do not determine legal customs treatment.
