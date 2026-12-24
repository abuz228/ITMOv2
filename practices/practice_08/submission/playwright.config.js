import { defineConfig } from '@playwright/test';

const port = process.env.PLAYWRIGHT_PORT ?? '5182';
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: './tests',
  use: {
    baseURL,
    ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}),
  },
  webServer: {
    command: 'node server.js',
    url: baseURL,
    env: { PORT: port },
  },
});
