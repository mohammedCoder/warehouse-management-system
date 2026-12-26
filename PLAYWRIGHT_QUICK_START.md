# Playwright Quick Start - 5 Minutes

## 1. Install & Build
```bash
npm install            # install deps
npx playwright install # install browsers
npm run build          # build frontend
```

## 2. Set Environment
```bash
# Start the stack
docker compose up -d

# Or just local backend + frontend
# Set BASE_URL for test runs
export BASE_URL=http://localhost:8080
```

## 3. Run First Test
```bash
npx playwright test tests/auth-tests.ts
```

## 4. View Results
- HTML report: `npx playwright test --reporter=html`
- Opens at: `playwright-report/index.html`

## 5. Cloudflare Tunnel Test
```bash
# If tunnel is running, get the URL from cloudflared
export BASE_URL=https://abc123-trycloudflare.com

npx playwright test tests/cloudflare-tests.ts
```

## 6. Common Commands
```bash
# Run all tests
npx playwright test

# Run specific file
npx playwright test tests/auth-tests.ts

# Headed mode (see browser)
npx playwright test --headed

# UI mode
npx playwright test --ui

# With trace
npx playwright test --trace=on

# Generate only report
npx playwright test --reporter=html
```

## 7. Troubleshooting
- **"Element not found"**: Check SELECTORS match the React build, increase timeout
- **"CORS blocked"**: Add tunnel URL to CORS_ORIGINS in backend/.env
- **"Cookie not sent"**: Verify credentials: include is on fetch, SESSION_COOKIE_SECURE flag
- **"Timeout"**: Ensure docker compose up is running, services are healthy