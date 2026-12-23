# Running the WMS

For the full developer architecture, environment, testing, migration, troubleshooting, and deployment checklist, see [RUNBOOK.md](./RUNBOOK.md).

This guide covers running the application locally with Docker Desktop and preparing a deployment for a production environment.

## Local environment (Docker Desktop)

### Requirements

- Docker Desktop with Docker Compose enabled.
- Ports `8080` (website) and Docker's internal network available.

### 1. Configure local secrets

From the project root, copy the example environment file once:

```bash
cp .env.example .env
```

Edit `.env` and replace both `POSTGRES_PASSWORD` and `JWT_SECRET_KEY` with different, randomly generated values. For example, generate a value with:

```bash
openssl rand -hex 32
```

Keep `.env` private and do not commit it. The example defaults `WMS_WEB_PORT` to `8080` and `SESSION_COOKIE_SECURE` to `false` for local HTTP.

### 2. Build and start

```bash
docker compose up --build -d
docker compose ps
```

Compose starts PostgreSQL, waits for its health check, runs the Alembic migration chain during API startup, and starts the web container. PostgreSQL and the API are only exposed on the Docker network; Nginx serves the frontend and proxies API and health requests. The migrations extend the existing schema for tenant access, ASN/SSCC receiving, fulfillment/returns, billing, country/trade data, integrations, idempotent pick scans, receipt request idempotency, and integration rate limits. They preserve existing rows; do not remove the `postgres_data` volume. Existing operators retain their prior access; assign new users and clients explicitly under **Team & access** and **Customers**.

Before upgrading an existing local database, make a backup:

```bash
docker compose exec -T db pg_dump -U wms_app -d wms -Fc > wms-before-upgrade.dump
```

Keep the dump in a secure location. Confirm it is non-empty before proceeding. To verify the schema revision after startup:

```bash
docker compose exec api alembic current
```

Confirm readiness:

```bash
curl http://localhost:8080/health/ready
```

Expected response includes `"status":"ready"` and `"database":"connected"`. Open **http://localhost:8080** for the app and **http://localhost:8080/api/docs** for the API docs.

### 3. Create an admin and sign in

Create the first administrator interactively. Choose your own email and strong password; the project does not define a default admin credential.

```bash
docker compose exec api python -m app.cli bootstrap-admin
```

Sign in at http://localhost:8080. To populate the local development database with a repeatable, linked demo dataset, run:

```bash
docker compose exec -it api python -m app.cli seed-demo --confirm-demo-data
```

The command is allowed only with `ENVIRONMENT=development`, requires the explicit `--confirm-demo-data` flag, and adds records without deleting or resetting existing records. It adds customers, warehouses, locations, products, inventory, receipts, pending inbound orders, pending/picking/shipped outbound orders, allocations, inventory adjustments/movements, audit entries, and warehouse membership rows. It uses an existing administrator for audit attribution; it does not create accounts or manufacture login sessions. Create operator accounts under **Team & access** and customer portal users from the relevant customer entry when you need those logins. A real login creates the session record.

### Bulk locations, CSV imports, and exports

- Add a unique warehouse code (for example `WH-01`) when creating a warehouse. New warehouses default to `Asia/Kuwait`; existing warehouse time zones are not changed automatically. Existing warehouses receive a code derived from their slug by the database migration.
- On **Warehouses & locations**, administrators can preview and generate inclusive aisle, bay, level, and pallet ranges. Codes are generated as `WAREHOUSE-AISLE-BAY-LEVEL-PALLET` (for example `WH-01-A-02-01-00`). Existing codes are skipped; each request is limited to 5,000 locations.
- On **Product catalog** and **Inventory**, administrators can download the CSV template, upload a completed file, preview validation results, then explicitly commit. Product CSVs accept optional UPC/EAN values; identifiers must be unique. Imports are atomic, limited to 5,000 rows and 5 MB, and create audit entries. Inventory CSVs create opening balances only; existing stock keys are rejected and must be corrected through an inventory adjustment.
- Staff can download the active product list and inventory as XLSX or PDF. Exports are limited to 25,000 XLSX rows or 5,000 PDF rows; narrow inventory exports with the SKU/product search before retrying if a limit is exceeded.

### Cycle counts and handheld scanning

- Staff can start a blind cycle-count task for all active locations in a warehouse or for one client. Task creation snapshots expected stock; expected quantities stay hidden while the task is being counted.
- Use an Android handheld scanner in keyboard-wedge mode: focus **Scan SKU or barcode**, scan, and let the scanner submit with Enter. Product SKU, UPC, and EAN values are recognized when present on the product record. The quantity field is an increment, so repeated scans add to that line. Lot-tracked products require a lot; expiry-tracked products require an expiry date.
- Counters must explicitly confirm an empty location. When all locations are counted, variances become visible. An administrator must request a blind recount for each variance location before approving reconciliation. If stock changed after the task snapshot or allocations exceed the count, reconciliation is blocked and the stock change must be investigated.
- Reconciliation updates inventory, adds movement and audit records, and completes the task. It does not silently overwrite stock changed during counting.
- **Warehouses & locations → Print A4 labels** creates a 2-column Code128 PDF for active locations (up to 500 labels; printable ASCII location codes up to 50 characters). The format is a starting point for office printers; validate sizing on your printer before production. Thermal-printer layouts are not included.
- The language toggle provides English/Arabic UI translation and RTL direction across the current screens. User-entered content, some server-generated validation errors, and browser/native device behavior still require localization QA. Timestamps in the count workflow display in Kuwait time.
- Receipt submissions carry a request UUID. An identical retry is safe and returns the current inbound order; reusing the UUID with changed receipt details returns HTTP 409. Pick scans also have request-level retry protection.
- Integration API keys default to 120 requests per minute and can be configured from 1 to 10,000. The per-key fixed-window counter is database-atomic and returns HTTP 429 with `Retry-After`; deploy an edge proxy/WAF for IP/global abuse controls.
- The web app can queue only receipt, pick-scan, and cycle-count line-update writes in IndexedDB and replay them when connectivity returns. A queued write is not server-confirmed until sync completes. It is bound to the signed-in user and expires after 14 days. The browser app does not cache API responses or support signing in after a full offline reload; queue contents are not encrypted by the app. For pilots, use managed devices with disk encryption and include a supervisor process for conflicts or failures.
- Partner-specific EDI is not available until a partner, message standard/version, implementation guide, code lists, acknowledgement rules, and sanitized examples are selected and supplied. Do not use the system as an EDI-certified connector until partner certification is complete.

### 4. Run the workflow tests

The test profile uses an in-memory SQLite database; it does not read or alter the persistent Compose PostgreSQL volume. The current migration chain has also been applied to a disposable PostgreSQL 17 database as part of local validation; this does not replace staging backup/restore and rollback testing.

```bash
docker compose --profile test run --build --rm test
```

The test exercises login and role restrictions, receiving, insufficient-stock handling, allocation, scan picking (including same-key retry and conflicting-key rejection), dispatch, balance updates, audit history, and customer portal isolation.

The product roadmap is not entirely production-ready: partner-specific EDI and offline-device security/conflict-resolution hardening remain outstanding, and Arabic browser/device QA is still required. Review the status and acceptance gates in [docs/user-stories/](./docs/user-stories/) before treating any pilot workflow as operationally certified.

### Local service commands

```bash
docker compose logs -f api       # Follow API and migration logs
docker compose ps                # Check service health
docker compose down              # Stop services, preserve database data
```

Database state is stored in the `postgres_data` Docker volume. Avoid `docker compose down -v` unless you intentionally want to delete that data. If port 8080 is occupied, set a different `WMS_WEB_PORT` in `.env` and restart the stack.

### Optional native development

For frontend-only development, install Node.js 22+ and npm dependencies, then run:

```bash
npm ci
npm run typecheck
npm run dev
```

The Vite development server is normally available at http://localhost:5173. This is frontend-only by default: Compose does not publish the API port to the host, so use the Docker Compose workflow above for a fully working end-to-end local app. To develop the frontend against a host-run API, configure a development API/database and the Vite proxy for that API.

## Production environment

### Important deployment limitation

The checked-in Compose file is designed for local evaluation: it includes a local PostgreSQL container and local CORS origins. Do not expose it directly to the public internet without adapting and reviewing the deployment configuration. Production infrastructure should be chosen and operated by the deployment owner.

### Production prerequisites

- A supported container runtime/orchestrator and a private network for API and database traffic.
- A managed or properly operated PostgreSQL database, automated backups, and tested restore procedures.
- A trusted DNS name and TLS termination at a reverse proxy or load balancer.
- A secrets manager or deployment-platform secret store; never bake credentials into images or source control.
- Monitoring, centralized logs, alerting, an upgrade/rollback procedure, and a tested recovery plan.

### Production deployment checklist

1. Run the workflow tests from a reviewed commit:

   ```bash
   docker compose --profile test run --build --rm test
   ```

2. Build production-targeted images, tag them for your private registry, and push immutable release tags. Replace the example registry and tag with your own:

   ```bash
   docker build -f Dockerfile.api --target runtime \
     -t registry.example.com/your-org/wms-api:release-tag .
   docker build -f Dockerfile \
     -t registry.example.com/your-org/wms-web:release-tag .
   docker push registry.example.com/your-org/wms-api:release-tag
   docker push registry.example.com/your-org/wms-web:release-tag
   ```

3. Configure the API's `DATABASE_URL` for the production PostgreSQL instance and supply a unique, random `JWT_SECRET_KEY` through the platform's secret mechanism. Set `ENVIRONMENT=production`. The `seed-demo` command refuses to run in production.

4. Configure the web proxy so `/api/` and `/health` reach the API over the private network. Do not publish the database or API directly to the internet.

5. Set `SESSION_COOKIE_SECURE=true` when the app is served over HTTPS. Configure CORS to only the exact trusted website origins. The current Compose CORS list is local-specific and must be replaced for production.

6. Terminate TLS at the trusted edge, set appropriate request/body/time limits, and confirm security headers and cookie behavior.

7. Run database migrations as a controlled release step before routing traffic to the new app version. The local Compose API command runs migrations automatically at startup; choose and document a migration strategy appropriate to the production runtime and number of API replicas.

8. Create the initial admin using the interactive CLI in a secure administrative context; do not put the password in deployment manifests or logs. Disable/remove bootstrap access after account setup if your operational process requires it.

9. Verify `/health/ready`, sign-in/logout, role restrictions, inventory workflows, audit records, backup/restore, and rollback behavior in staging before production traffic.

10. Rotate secrets, monitor database capacity and application errors, and periodically test restore and incident-response procedures.

The repository does not include managed-database provisioning, TLS certificates, a production secrets manager, or production observability. Completing this checklist requires environment-specific engineering and operational review; a successful local Compose run alone is not production certification.
