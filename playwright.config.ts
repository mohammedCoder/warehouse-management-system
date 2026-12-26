import { defineConfig, devices } from '@playwright/test';

// Base URL can be overridden via env var: BASE_URL=http://localhost:8080 npx playwright test
// Or for tunnel: BASE_URL=https://<tunnel>.trycloudflare.com npx playwright test
const baseURL = process.env.BASE_URL || 'http://localhost:8080';

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  expect: {
    timeout: 5_000,
  },
  fullyParallel: true,
  workers: process.env.CI ? 1 : undefined,
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report' }],
  ],

  use: {
    baseURL,
    headless: process.env.CI === 'true',
    // Use Firefox since it's available in this environment
    channel: 'firefox',
    trace: 'retain-on',
    viewport: { width: 1280, height: 720 },

    // Collect slow test data
    actionTimeout: 10_000,
    navigationTimeout: 20_000,
  },

  // Projects configuration - different browsers
  projects: [
    {
      name: 'Firefox',
      use: { ...devices['Desktop Firefox'] },
    },
  ],

  // Shared test options for multiple projects
  // use: { ...devices['Desktop Firefox'] },
});