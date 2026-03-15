import { test, expect } from '@playwright/test';
import { login, mockApi } from './helpers';

test.describe('Memory Search', () => {
  test.beforeEach(async ({ page }) => {
    const mocks = mockApi(page);
    await mocks.setupAll();
    await mocks.mockSearchMemories();
    await login(page);
  });

  test('form renders with workspace pre-filled', async ({ page }) => {
    await page.getByRole('link', { name: 'Memory Search' }).click();
    await expect(page.getByText('Memory Search')).toBeVisible();
    // Workspace should be auto-filled and disabled
    const wsInput = page.locator('input[disabled]');
    await expect(wsInput).toHaveValue('ws_test');
  });

  test('submit search and display results', async ({ page }) => {
    await page.getByRole('link', { name: 'Memory Search' }).click();
    await page.getByPlaceholder(/What did the user/).fill('test query');
    await page.getByRole('button', { name: 'Search Memories' }).click();
    // Should show results
    await expect(page.getByText('Episodic Memories')).toBeVisible();
    await expect(page.getByText('Test episodic memory')).toBeVisible();
  });

  test('shows semantic result section', async ({ page }) => {
    await page.getByRole('link', { name: 'Memory Search' }).click();
    await page.getByPlaceholder(/What did the user/).fill('preferences');
    await page.getByRole('button', { name: 'Search Memories' }).click();
    await expect(page.getByText('Semantic Memories')).toBeVisible();
    await expect(page.getByText('Color preference')).toBeVisible();
    await expect(page.getByText('Blue')).toBeVisible();
  });

  test('shows error on empty search', async ({ page }) => {
    await page.getByRole('link', { name: 'Memory Search' }).click();
    await page.getByRole('button', { name: 'Search Memories' }).click();
    await expect(page.getByText('Please enter a search query')).toBeVisible();
  });
});
