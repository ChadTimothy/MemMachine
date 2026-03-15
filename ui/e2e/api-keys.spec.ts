import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('API Keys', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await mocks.mockCreateApiKey();
    await mocks.mockRevokeApiKey();
    await login(page);
  });

  test('lists API keys', async ({ page }) => {
    await page.getByRole('link', { name: 'Access Tokens' }).click();
    await expect(page.getByText('Production Key')).toBeVisible();
    await expect(page.getByText('read')).toBeVisible();
    await expect(page.getByText('write')).toBeVisible();
  });

  test('create modal with scopes checkboxes', async ({ page }) => {
    await page.getByRole('link', { name: 'Access Tokens' }).click();
    await page.getByRole('button', { name: 'Create Token' }).click();
    await expect(page.getByText('Create Access Token')).toBeVisible();
    // Scopes checkboxes should be present
    await expect(page.getByText('Read own memories')).toBeVisible();
    await expect(page.getByText('Read/write own memories')).toBeVisible();
    await expect(page.getByText('Full workspace management')).toBeVisible();
  });

  test('creates new key and shows secret', async ({ page }) => {
    await page.getByRole('link', { name: 'Access Tokens' }).click();
    await page.getByRole('button', { name: 'Create Token' }).click();
    await page.getByPlaceholder('Production API Key').fill('My New Key');
    await page.getByRole('button', { name: 'Create' }).click();
    // Should show the new key dialog
    await expect(page.getByText('Token Created!')).toBeVisible();
    await expect(page.getByText('mm_test_new_secret_key_abc123')).toBeVisible();
  });

  test('copy button works', async ({ page }) => {
    await page.getByRole('link', { name: 'Access Tokens' }).click();
    await page.getByRole('button', { name: 'Create Token' }).click();
    await page.getByPlaceholder('Production API Key').fill('Copy Test');
    await page.getByRole('button', { name: 'Create' }).click();
    await expect(page.getByText('Token Created!')).toBeVisible();
    await page.getByRole('button', { name: 'Copy to Clipboard' }).click();
    await expect(page.getByText('Copied!')).toBeVisible();
  });

  test('revoke key', async ({ page }) => {
    await page.getByRole('link', { name: 'Access Tokens' }).click();
    // Need to handle the confirm dialog
    page.on('dialog', (dialog) => dialog.accept());
    // Click the delete button on the first key
    await page.locator('button').filter({ has: page.locator('svg.lucide-trash-2') }).first().click();
    // After revocation, key should be removed from list
    await expect(page.getByText('Production Key')).not.toBeVisible();
  });
});
