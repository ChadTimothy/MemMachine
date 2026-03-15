import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Session Detail', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await mocks.mockSession();
    await mocks.mockAddMemory();
    await login(page);
  });

  test('shows session info', async ({ page }) => {
    await page.goto('/sessions/sess_1');
    await expect(page.getByText('sess_1')).toBeVisible();
    await expect(page.getByText('First session')).toBeVisible();
  });

  test('shows session metadata', async ({ page }) => {
    await page.goto('/sessions/sess_1');
    await expect(page.getByText('Session Info')).toBeVisible();
    await expect(page.getByText('topic')).toBeVisible();
    await expect(page.getByText('testing')).toBeVisible();
  });

  test('add message modal opens and sends', async ({ page }) => {
    await page.goto('/sessions/sess_1');
    await page.getByRole('button', { name: 'Add Message' }).click();
    await expect(page.getByText('Add Message').last()).toBeVisible();
    await page.getByPlaceholder('Enter message...').fill('Hello, world!');
    await page.getByRole('button', { name: 'Send' }).click();
    // Modal should close after sending
    await expect(page.getByPlaceholder('Enter message...')).not.toBeVisible();
  });

  test('back navigation works', async ({ page }) => {
    await page.goto('/sessions/sess_1');
    await page.getByText('Back to Conversations').click();
    await expect(page).toHaveURL(/\/sessions$/);
  });
});
