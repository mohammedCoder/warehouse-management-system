# Playwright Automated Testing Guide
## WMS Cloudflare Hybrid Architecture

## Overview
This document explains how to run, maintain, and extend the Playwright automated test suite for the Warehouse Management System with Cloudflare hybrid architecture.

## Project Structure
```
tests/
  auth-tests.ts        # Authentication test cases (AUTH-01 to AUTH-09)
  e2e-tests.ts         # End-to-end critical flows (E2E-01 to E2E-04)
  cloudflare-tests.ts  # Cloudflare-specific tests (CF-01 to CF-07)
playwright.config.ts   # Playwright configuration
```

## Prerequisites

### 1. Environment Setup
```bash
# Install dependencies
npm install

# Install Playwright browsers
npx playwright install

# Build the frontend
npm run build
```

### 2. Required Environment Variables
Create a `.env.test` file or export these variables:

| Variable | Description | Example |
|----------|-------------|---------|
| `BASE_URL` | Base URL for the app | `http://localhost:8080` or `https://<tunnel>.trycloudflare.com` |
| `TUNNEL_URL` | Cloudflare Tunnel URL (optional) | `https://abc123-trycloudflare.com` |
| `CLOUDFLARE_TUNNEL_TOKEN` | Cloudflare Tunnel auth token | Set in root `.env` |

### 3. Test Data
The tests use these default credentials:
- **Admin**: `admin@wms.test` / `password123`
- **Other users**: Configured in the test data setup

## Running Tests

### Basic Usage
```bash
# Run all tests
npx playwright test

# Run specific test file
npx playwright test tests/auth-tests.ts

# Run tests in headed mode (see browser)
npx playwright test --ui
```

### With Custom Base URL
```bash
# Local development
BASE_URL=http://localhost:8080 npx playwright test

# Cloudflare Tunnel
BASE_URL=https://my-wms-url.trycloudflare.com npx playwright test
```

### CI/CD Integration
```bash
# Run in headless mode (CI default)
npx playwright test

# Generate HTML report
npx playwright test --reporter=html

# Report available at: playwright-report/index.html
```

## Test Categories

### 1. Authentication Tests (`auth-tests.ts`)
| Test ID | Description | Priority |
|---------|-------------|--------|
| AUTH-01 | Valid login | High |
| AUTH-02 | Invalid password | High |
| AUTH-03 | Empty fields validation | Medium |
| AUTH-05 | Logout | High |
| AUTH-08 | Direct URL access without permission | High |
| AUTH-09 | Role-based access | High |

**Key Points:**
- Tests verify cookie-based authentication (`wms_session`)
- All API calls use `credentials: include`
- Role-based access checks menu visibility
- Direct URL access is denied when not authenticated

### 2. End-to-End Critical Flows (`e2e-tests.ts`)
| Test ID | Description | Priority |
|---------|-------------|--------|
| E2E-01 | Full cycle: customer → PO → ASN → receive → ship | High |
| E2E-02 | Partial inbound/outbound flow | High |
| E2E-03 | Multi-storer data isolation | High |

**Key Points:**
- Tests the complete business workflow
- Verifies inventory balance after receipts and shipments
- Confirms data isolation between storers
- Must pass before proceeding to other test phases

### 3. Cloudflare Hybrid Tests (`cloudflare-tests.ts`)
| Test ID | Description | Priority |
|---------|-------------|--------|
| CF-01 | Page access over tunnel URL | High |
| CF-02 | API call with cookie over HTTPS | High |
| CF-03 | CORS preflight over tunnel origin | Medium |
| CF-05 | Mixed origins (localhost + tunnel) | Medium |
| CF-06 | Tunnel URL change resilience | Medium |
| CF-07 | Secure cookie flag behavior | Medium |

**Key Points:**
- **CF-01**: Verifies Cloudflare Pages `_redirects` routing works
- **CF-02**: Confirms `wms_session` cookie is sent on HTTPS requests
- **CF-03**: Tests CORS preflight handling with tunnel origins
- **CF-05**: Ensures both localhost and tunnel URLs work
- **CF-06**: Checks app state persists after tunnel renewal
- **CF-07**: Verifies cookie Secure attribute in production

## Test Execution Workflow

### Phase 1: Foundation
```bash
# Start the stack
docker compose up -d

# Wait for services to be ready
# Then run:
BASE_URL=http://localhost:8080 npx playwright test tests/auth-tests.ts
```

### Phase 2: Master Data
```bash
# Run master data tests
npx playwright test tests/auth-tests.ts tests/e2e-tests.ts
```

### Phase 3: Full E2E
```bash
# Run all critical flows
npx playwright test --project=Chromium
```

### Phase 4: Cloudflare Hybrid
```bash
# With tunnel active
BASE_URL=https://your-tunnel-url.trycloudflare.com npx playwright test tests/cloudflare-tests.ts
```

## Debugging Tests

### View Trace
```bash
# Run with trace enabled
npx playwright test --trace=on

# View trace file after test failure
npx playwright show-trace trace.zip
```

### Interactive Test Runner
```bash
npx playwright test --debug
# Opens Playwright Test UI
```

### Browser Debugging
```bash
# Run in headed mode
npx playwright test --headed

# Or use UI mode
npx playwright test --ui
```

## Common Issues & Solutions

### 1. "Timed out waiting for page to load"
- **Cause**: Service not ready, wrong BASE_URL
- **Solution**: Ensure `docker compose up` is running, check correct BASE_URL

### 2. "CORS policy block"
- **Cause**: Tunnel URL not in CORS_ORIGINS
- **Solution**: Add tunnel URL to `CORS_ORIGINS` in backend `.env`

### 3. "Cookie not found"
- **Cause**: `credentials: include` not used, or `SESSION_COOKIE_SECURE` mismatch
- **Solution**: Check `allow_credentials=True` in FastAPI, verify cookie attributes

### 4. "Element not found"
- **Cause**: Page didn't load completely, wrong selectors
- **Solution**: Increase timeouts, check selectors match the React component structure

### 4. "Test flakiness"
- **Cause**: Race conditions, shared state between tests
- **Solution**: Use `test.describe.serial()`, clear state between tests, use unique test data

## Maintaining the Test Suite

### Adding New Tests
1. Create a new test file in `tests/` directory
2. Import `test, expect` from `@playwright/test`
3. Use `test.describe()` to group related tests
4. Run `npx playwright test` to verify

### Updating Selectors
- Use text-based selectors (`page.locator('text=Save')`) for resilience
- Avoid brittle CSS classes that change on rebuild
- Use `page.getByRole()` and `page.getByText()` whenever possible

### Changing Base URL
1. Update `BASE_URL` env variable
2. Regenerate any test data specific to the old URL
3. Run full test suite to verify

## KT Checklist for New Testers

### Onboarding Steps
- [ ] Clone the repository and run `npm install`
- [ ] Install Playwright browsers: `npx playwright install`
- [ ] Build frontend: `npm run build`
- [ ] Set up `.env.test` with required variables
- [ ] Start infrastructure: `docker compose up -d`
- [ ] Run first test: `npx playwright test`
- [ ] Review test failures and fix as needed

### First Test Run
- [ ] Run auth tests: `npx playwright test tests/auth-tests.ts`
- [ ] Verify AUTH-01 (valid login) passes
- [ ] Check AUTH-02 (invalid password) shows error
- [ ] Confirm AUTH-05 (logout) works

### Cloudflare-Specific Verification
- [ ] Run CF-01 with tunnel URL
- [ ] Verify cookies are sent correctly (check DevTools Application tab)
- [ ] Confirm CORS allows both localhost and tunnel origins
- [ ] Test tunnel renewal scenario (CF-06)

### Reporting Failures
- [ ] Always include: test name, error message, browser/OS
- [ ] Attach trace file: `npx playwright show-trace`
- [ ] Include `BASE_URL` and environment details
- [ ] Note which test data was used

## Additional Resources

- [Playwright Documentation](https://playwright.dev/docs)
- [WMS Test Plan Reference](WMS_Test_Cases.md)
- [Cloudflare Tunnel Setup Guide](docs/RUNBOOK.md)
- [API Documentation](backend/app/main.py)