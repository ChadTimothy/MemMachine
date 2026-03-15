import { test, expect } from '@playwright/test';
import { mockApi, TEST_API_KEY } from './helpers';

test.describe('Login Page', () => {
  test('renders login form', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByText('MemMachine')).toBeVisible();
    await expect(page.getByPlaceholder('mm_live_...')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign In' })).toBeVisible();
  });

  test('shows error on empty submit', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: 'Sign In' }).click();
    await expect(page.getByText('Please enter an API key')).toBeVisible();
  });

  test('shows error on invalid key', async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.mockValidateKey(false);
    await page.goto('/');
    await page.getByPlaceholder('mm_live_...').fill('invalid_key');
    await page.getByRole('button', { name: 'Sign In' }).click();
    await expect(page.getByText('Invalid API key')).toBeVisible();
  });

  test('successful login navigates to dashboard', async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.mockValidateKey(true);
    await mocks.setupAll();
    await page.goto('/');
    await page.getByPlaceholder('mm_live_...').fill(TEST_API_KEY);
    await page.getByRole('button', { name: 'Sign In' }).click();
    await expect(page.getByText('Dashboard')).toBeVisible();
  });
});
