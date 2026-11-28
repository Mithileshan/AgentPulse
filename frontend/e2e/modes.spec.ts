import { expect, test } from '@playwright/test';

test('live mode is labeled separately and keeps simulation controls offline', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByText('Backend connected')).toBeVisible();
  const mode = page.getByLabel('AGENT MODE');
  await expect(mode).toHaveValue('offline');
  await expect(page.getByLabel('STREAM SPEED')).toBeVisible();
  await mode.selectOption('live');
  await expect(page.getByText('Live AI agent.', { exact: true })).toBeVisible();
  await expect(page.getByText('No GitHub tools called yet.')).toBeVisible();
  await expect(page.locator('.progress-track')).toHaveCount(0);
  await expect(page.getByLabel('STREAM SPEED')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /OFF.*normal run/ })).toHaveCount(0);
  await mode.selectOption('offline');
  await page.getByRole('button', { name: 'Run research workflow' }).click();
  await expect(page.getByText('100%', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Experiment log' }).click();
  await expect(page.getByRole('article').getByText('Offline simulation', { exact: true })).toBeVisible();
});
