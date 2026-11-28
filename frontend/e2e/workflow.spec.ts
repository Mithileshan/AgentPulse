import { expect, test, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';

type WireEvent = {
  type: string;
  delta?: string;
  code?: string;
  runId?: string;
  snapshot?: { topic: string };
};

const start = (page: Page) => page.getByRole('button', { name: 'Run research workflow' });
const answer = (page: Page) => page.locator('.answer-content');

async function exportTrace(page: Page): Promise<WireEvent[]> {
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export trace (.json)' }).click();
  const download = await downloadPromise;
  const data = JSON.parse(await readFile(await download.path(), 'utf8'));
  return data.events.map(({ event }: { event: WireEvent }) => event);
}

async function finish(page: Page, terminal: 'RUN_FINISHED' | 'RUN_ERROR') {
  await page.getByLabel('Filter protocol events').selectOption('LIFECYCLE');
  await page.getByText(terminal, { exact: true }).click();
  await expect(page.locator('.json-view')).toContainText(terminal);
  const events = await exportTrace(page);
  expect(events[0].type).toBe('RUN_STARTED');
  expect(events.at(-1)?.type).toBe(terminal);
  return events;
}

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await expect(page.getByText('Backend connected')).toBeVisible();
});

test('successful SSE run renders progress, streamed report and inspectable trace', async ({ page }) => {
  const responsePromise = page.waitForResponse(response =>
    new URL(response.url()).pathname === '/agent' && response.request().method() === 'POST');
  await start(page).click();
  const response = await responsePromise;
  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toContain('text/event-stream');
  const events = await finish(page, 'RUN_FINISHED');
  await expect(page.getByText('100%', { exact: true })).toBeVisible();
  await expect(page.locator('.timeline-step.finished')).toHaveCount(3);
  const chunks = events.filter(event => event.type === 'TEXT_MESSAGE_CONTENT');
  expect(chunks.length).toBeGreaterThan(1);
  expect(await answer(page).textContent()).toBe(chunks.map(event => event.delta).join(''));
  await page.getByLabel('Filter protocol events').selectOption('STATE');
  await page.getByText('STATE_DELTA', { exact: true }).last().click();
  await expect(page.locator('.json-view')).toContainText('"value": 100');
  console.log('HTTP 200 SSE, %d events, %d text chunks, 3 completed tools, 100%%', events.length, chunks.length);
});

test('injected failure is terminal and a subsequent run on the same page succeeds', async ({ page }) => {
  await page.getByRole('button', { name: /OFF.*normal run/ }).click();
  await start(page).click();
  const failure = await finish(page, 'RUN_ERROR');
  expect(failure.at(-1)?.code).toBe('DEMO_TOOL_FAILURE');
  expect(failure.some(event => event.type === 'RUN_FINISHED')).toBe(false);
  await expect(page.locator('.error-banner')).toContainText('compare_options');
  await expect(page.locator('.timeline-step.finished')).toHaveCount(1);
  await expect(answer(page)).toHaveCount(0);

  await page.getByRole('button', { name: /ON.*force failure/ }).click();
  await start(page).click();
  const recovery = await finish(page, 'RUN_FINISHED');
  expect(recovery[0].runId).not.toBe(failure[0].runId);
  expect(recovery.some(event => event.type === 'RUN_ERROR')).toBe(false);
  await expect(page.locator('.error-banner')).toHaveCount(0);
  await expect(page.locator('.timeline-step.finished')).toHaveCount(3);
  await expect(page.getByText('2 runs started in this session')).toBeVisible();
  console.log('DEMO_TOOL_FAILURE with 1 completed tool; fresh run ID, 3 tools and RUN_FINISHED on retry; session count 2');
});

test('custom topic preserves special characters and discloses simulation', async ({ page }) => {
  const topic = 'Caf\u00e9 \u6771\u4eac \u{1F680} "quotes" \\ <tag> &';
  await page.getByLabel('RESEARCH TOPIC').fill(topic);
  await start(page).click();
  const events = await finish(page, 'RUN_FINISHED');
  expect(events.find(event => event.type === 'STATE_SNAPSHOT')?.snapshot?.topic).toBe(topic);
  await expect(answer(page)).toContainText(topic);
  await expect(answer(page)).toContainText('protocol demonstration, not a factual research answer');
  await expect(answer(page).locator('tag')).toHaveCount(0);
  console.log('Unicode, quotes, backslash, angle brackets and ampersand survived SSE and displayed as text');
});

test('offline transport failure clears on retry after reconnection', async ({ page, context }) => {
  await context.setOffline(true);
  try {
    await start(page).click();
    await expect(page.locator('.error-banner')).toBeVisible();
    await expect(start(page)).toBeEnabled();
    console.log('Offline transport error shown: %s', await page.locator('.error-banner').textContent());
  } finally {
    await context.setOffline(false);
  }
  await start(page).click();
  await finish(page, 'RUN_FINISHED');
  await expect(page.locator('.error-banner')).toHaveCount(0);
  await expect(page.getByText('100%', { exact: true })).toBeVisible();
  console.log('Reconnected and completed a fresh stream at 100%');
});
