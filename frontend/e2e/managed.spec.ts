import { expect, test, type Page } from '@playwright/test';

async function queue(page: Page) {
  await page.goto('/');
  await page.locator('summary').filter({ hasText: 'Managed runs' }).click();
  const response = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/runs'));
  await page.getByRole('button', { name: 'Queue for approval' }).click();
  const created = await response;
  expect(created.status()).toBe(202);
  const { id } = await created.json();
  const row = page.locator('details p').filter({ hasText: id.slice(0, 8) });
  await expect(row).toContainText('awaiting_approval');
  return { row, url: created.url() + '/' + id };
}

test('approve and reconnect after a numbered frame without gaps or duplicates', async ({ page }) => {
  const { row, url } = await queue(page);
  await row.getByRole('button', { name: 'Approve' }).click();
  const ids = await page.evaluate(async endpoint => {
    const first = await new Promise<number>((resolve, reject) => {
      const source = new EventSource(endpoint);
      source.onmessage = event => {
        source.close();
        resolve(Number(event.lastEventId));
      };
      source.onerror = () => { source.close(); reject(Error('SSE failed')); };
    });
    const replay = await fetch(endpoint, {headers: {'Last-Event-ID': String(first)}});
    if (!replay.ok) throw Error('Replay failed');
    return [first, ...Array.from((await replay.text()).matchAll(/^id: (\d+)$/gm), m => Number(m[1]))];
  }, url + '/events');
  await expect(row).toContainText('completed', { timeout: 10000 });
  const result = await (await page.request.get(url)).json();
  expect(ids.length).toBeGreaterThan(3);
  expect(ids).toEqual(result.events.map((_: unknown, i: number) => i + 1));
  await expect(page.locator('details pre')).toContainText('RUN_FINISHED');
  await page.locator('details').screenshot({ path: 'test-results/managed-completed.png' });
});

test('cancel a running workflow from its history row', async ({ page }) => {
  const { row, url } = await queue(page);
  const approved = page.waitForResponse(r => r.url() === url + '/approve');
  await row.getByRole('button', { name: 'Approve' }).click();
  expect((await approved).status()).toBe(200);
  await row.getByRole('button', { name: 'Cancel' }).click();
  await expect(row).toContainText('cancelled');
  expect((await (await page.request.get(url)).json()).status).toBe('cancelled');
});
