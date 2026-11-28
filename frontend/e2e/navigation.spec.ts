import { expect, test } from '@playwright/test';

test('navigation opens all views and supports browser history and deep links', async ({ page }) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Dashboard' });
  const explorer = nav.getByRole('link', { name: 'Protocol explorer' });
  const architecture = nav.getByRole('link', { name: 'Architecture' });
  const log = nav.getByRole('link', { name: 'Experiment log' });

  await expect(explorer).toHaveAttribute('aria-current', 'page');
  await architecture.click();
  await expect(architecture).toHaveAttribute('aria-current', 'page');
  await expect(page.getByRole('heading', { name: 'Architecture', exact: true })).toBeVisible();
  await expect(page.getByRole('list', { name: 'Run request flow' }).getByRole('heading'))
    .toHaveText(['React', 'AG-UI Client', 'FastAPI', 'Agent Runtime']);
  await expect(page.getByRole('heading', { name: 'Server-Sent Events (SSE)' })).toBeVisible();

  await log.click();
  await expect(log).toHaveAttribute('aria-current', 'page');
  await expect(page.getByText('No finished runs yet.')).toBeVisible();
  await page.goBack();
  await expect(architecture).toHaveAttribute('aria-current', 'page');
  await page.reload();
  await expect(architecture).toHaveAttribute('aria-current', 'page');
  await explorer.click();
  await expect(page.getByRole('heading', { name: 'Launch an agent run' })).toBeVisible();
});

test('run history captures success and failure independently of the active trace', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByText('Backend connected')).toBeVisible();
  const nav = page.getByRole('navigation', { name: 'Dashboard' });
  const explorer = nav.getByRole('link', { name: 'Protocol explorer' });
  const log = nav.getByRole('link', { name: 'Experiment log' });
  const run = page.getByRole('button', { name: 'Run research workflow' });
  const topic = page.getByLabel('RESEARCH TOPIC');

  await page.getByLabel('STREAM SPEED').selectOption('1');
  await run.click();
  await log.click();
  await expect(page.getByText('No finished runs yet.')).toBeVisible();
  const success = page.getByRole('article', { name: 'Compare FastAPI, Flask and Django' });
  await expect(success.getByText('Completed', { exact: true })).toBeVisible();
  await expect(success.getByText('82 events')).toBeVisible();
  await expect(success.getByText('3 tool results')).toBeVisible();
  await expect(success.getByText('gather_examples')).toBeVisible();
  await expect(success.getByText(/typed request models/)).toBeVisible();

  await explorer.click();
  await expect(page.getByText('100%', { exact: true })).toBeVisible();
  await expect(page.getByText('RUN_FINISHED', { exact: true })).toBeVisible();
  await topic.fill('History failure example');
  await page.getByRole('button', { name: /OFF.*normal run/ }).click();
  await run.click();
  await expect(page.locator('.error-banner')).toContainText('compare_options');
  await log.click();

  const failure = page.getByRole('article', { name: 'History failure example' });
  await expect(failure.getByText('Failed', { exact: true })).toBeVisible();
  await expect(failure.getByText('16 events')).toBeVisible();
  await expect(failure.getByText('1 tool result')).toBeVisible();
  await expect(failure.getByText(/DEMO_TOOL_FAILURE.*compare_options/)).toBeVisible();
  await expect(page.getByRole('article').first()).toHaveAccessibleName('History failure example');

  await explorer.click();
  await page.getByRole('button', { name: 'Reset experiment' }).click();
  await expect(page.getByText('No protocol events yet')).toBeVisible();
  await log.click();
  await expect(page.getByRole('article')).toHaveCount(2);
  await expect(failure).toBeVisible();
  await expect(success).toBeVisible();
});

test('navigation remains accessible on a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Dashboard' });

  await nav.getByRole('link', { name: 'Architecture' }).click();
  await expect(page.getByRole('heading', { name: 'Agent Runtime' })).toBeVisible();
  await nav.getByRole('link', { name: 'Experiment log' }).click();
  await expect(page.getByRole('heading', { name: 'Experiment log' })).toBeVisible();
  await nav.getByRole('link', { name: 'Protocol explorer' }).click();
  await expect(page.getByRole('button', { name: 'Run research workflow' })).toBeVisible();
});
