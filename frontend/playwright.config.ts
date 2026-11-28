import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  reporter: [['list']],
  use: {
    baseURL: process.env.AGENTPULSE_DASHBOARD_URL ?? 'http://127.0.0.1:5173',
    launchOptions: { executablePath: process.env.AGENTPULSE_CHROMIUM_PATH },
  },
});
