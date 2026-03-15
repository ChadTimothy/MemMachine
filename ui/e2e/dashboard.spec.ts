import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Dashboard', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await login(page);
  });

  test('shows stats cards', async ({ page }) => {
    await expect(page.getByText('Organizations')).toBeVisible();
    await expect(page.getByText('Participants')).toBeVisible();
    await expect(page.getByText('Conversations')).toBeVisible();
    await expect(page.getByText('Memories')).toBeVisible();
  });

  test('shows recent conversations list', async ({ page }) => {
    await expect(page.getByText('Recent Conversations')).toBeVisible();
    await expect(page.getByText('sess_1')).toBeVisible();
  });

  test('shows organizations list', async ({ page }) => {
    await expect(page.getByText('Test Workspace')).toBeVisible();
  });

  test('links to workspaces', async ({ page }) => {
    await page.getByText('Manage').click();
    await expect(page).toHaveURL(/\/workspaces/);
  });
});
