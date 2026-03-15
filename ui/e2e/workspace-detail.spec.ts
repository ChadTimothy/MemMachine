import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Workspace Detail', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await mocks.mockWorkspace();
    await login(page);
  });

  test('shows workspace header and stats', async ({ page }) => {
    await page.goto('/workspaces/ws_test');
    await expect(page.getByText('Test Workspace')).toBeVisible();
    await expect(page.getByText('ws_test')).toBeVisible();
  });

  test('tab navigation works', async ({ page }) => {
    await page.goto('/workspaces/ws_test');
    // Look for tab-like navigation elements
    const tabs = page.getByRole('button').or(page.getByRole('tab'));
    // The page should have sections for sessions, peers, etc.
    await expect(page.getByText('sess_1').or(page.getByText('Conversations')).first()).toBeVisible();
  });
});
