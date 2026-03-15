import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Workspaces', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await login(page);
  });

  test('lists existing workspaces', async ({ page }) => {
    await page.getByRole('link', { name: 'Organizations' }).click();
    await expect(page.getByText('Test Workspace')).toBeVisible();
    await expect(page.getByText('ws_test')).toBeVisible();
  });

  test('opens create modal and creates workspace', async ({ page }) => {
    await page.getByRole('link', { name: 'Organizations' }).click();
    await page.getByRole('button', { name: /Create/i }).click();
    // Fill the create form
    await page.getByPlaceholder(/workspace.*id/i).first().fill('ws_new');
    await page.getByPlaceholder(/name/i).first().fill('New Workspace');
    await page.getByRole('button', { name: /Create$/i }).last().click();
    // Should close modal (or show new workspace in list)
  });

  test('navigates to workspace detail', async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.mockWorkspace();
    await page.getByRole('link', { name: 'Organizations' }).click();
    await page.getByText('Test Workspace').first().click();
    await expect(page).toHaveURL(/\/workspaces\/ws_test/);
  });
});
