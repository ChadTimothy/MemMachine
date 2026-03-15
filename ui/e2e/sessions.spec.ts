import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Sessions', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await login(page);
  });

  test('lists sessions in current workspace', async ({ page }) => {
    await page.getByRole('link', { name: 'Conversations' }).click();
    await expect(page.getByText('sess_1')).toBeVisible();
    await expect(page.getByText('sess_2')).toBeVisible();
  });

  test('opens create modal and creates session', async ({ page }) => {
    await page.getByRole('link', { name: 'Conversations' }).click();
    await page.getByRole('button', { name: /Create|New/i }).click();
    await page.getByPlaceholder(/session.*id/i).first().fill('sess_new');
    await page.getByRole('button', { name: /Create$/i }).last().click();
  });

  test('navigates to session detail', async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.mockSession();
    await page.getByRole('link', { name: 'Conversations' }).click();
    await page.getByText('sess_1').first().click();
    await expect(page).toHaveURL(/\/sessions\/sess_1/);
  });
});
