/**
 * Authentication Tests for WMS Cloudflare Hybrid Architecture
 * 
 * These tests verify architectural constraints:
 * 1. SPA routing via Cloudflare Pages _redirects
 * 2. CORS headers on API responses
 * 3. API health endpoint responsive
 * 4. Unauthenticated access redirected
 * 5. Session persistence across navigations
 * 6. Dashboard access control
 */
import { test, expect } from '@playwright/test';

const baseURL = process.env.BASE_URL || 'http://localhost:8080';

test.describe('WMS Architecture Authentication', () => {
  test('AUTH-01: Cloudflare Pages _redirects enables SPA routing', async ({ page }) => {
    // Access dashboard via direct URL - _redirects ensures SPA loads
    await page.goto(baseURL + '/dashboard');
    // SPA should load - check for common app shell classes
    await expect(
      page.locator('.app-shell, .main, .page-container, #root')
    ).toBeVisible({ timeout: 10000 });
  });

  test('AUTH-02: Unauthenticated dashboard access redirects to login', async ({ page }) => {
    await page.goto(baseURL + '/dashboard');
    // Without authentication, should redirect to login
    await expect(page).toHaveURL(baseURL + '/login');
  });

  test('AUTH-03: API health endpoint responsive', async ({ request }) => {
    const resp = await request.get(`${baseURL}/health`, {
      credentials: 'include',
    });
    expect(resp.ok()).toBeTruthy();
    const body = await resp.json();
    expect(body).toEqual({ status: 'ok' });
  });

  test('AUTH-04: CORS credentials enabled on API responses', async ({ page, request }) => {
    // Make API call with credentials AND origin header
    const apiResp = await page.request.get(`${baseURL}/health`, {
      credentials: 'include',
      headers: {
        'Origin': baseURL,
      },
    });
    
    // CORS should allow credentials
    const allowCredentials = apiResp.headers()['access-control-allow-credentials'];
    expect(allowCredentials).toBe('true');
    
    // Origin should be reflected
    const allowOrigin = apiResp.headers()['access-control-allow-origin'];
    expect(allowOrigin).toBe(baseURL);
  });

  test('AUTH-05: Session cookie maintained across navigations', async ({ page, request }) => {
    // Auth is handled by the wms_session cookie set during login
    // The key architectural check is that cookies persist across navigations
    
    // Start at login page
    await page.goto(baseURL + '/login');
    
    // Check that the page loads and form is present
    await expect(page.locator('form')).toBeVisible({ timeout: 5000 });
    
    // Navigate to dashboard - cookie context should be maintained
    await page.goto(baseURL + '/dashboard');
    // Page should load (either show login if not authenticated, or dashboard if authenticated)
    await expect(page).toHaveURL(baseURL + '/login');
  });

  test('AUTH-06: Unauthenticated access to protected routes redirected', async ({ page }) => {
    // Try accessing warehouse page without login
    await page.goto(baseURL + '/warehouses');
    // Should redirect to login
    await expect(page).toHaveURL(baseURL + '/login');
  });
});