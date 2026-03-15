import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Peers', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await login(page);
  });

  test('lists peers in current workspace', async ({ page }) => {
    await page.getByRole('link', { name: 'Participants' }).click();
    await expect(page.getByText('Test User')).toBeVisible();
    await expect(page.getByText('Test Agent')).toBeVisible();
  });

  test('opens create modal and creates peer', async ({ page }) => {
    await page.getByRole('link', { name: 'Participants' }).click();
    await page.getByRole('button', { name: /Create|Add/i }).click();
    // Fill peer form fields
    await page.getByPlaceholder(/peer.*id/i).first().fill('peer_new');
    await page.getByPlaceholder(/name/i).first().fill('New Peer');
    await page.getByRole('button', { name: /Create$/i }).last().click();
  });

  test('shows peer type badges', async ({ page }) => {
    await page.getByRole('link', { name: 'Participants' }).click();
    await expect(page.getByText('user').first()).toBeVisible();
    await expect(page.getByText('agent').first()).toBeVisible();
  });
});
