import { defineConfig, devices } from '@playwright/test'

// The backend must be running (API_URL) with demo accounts created by `python -m app.cli seed-demo`.
// PW_CHANNEL=msedge or chrome uses an installed browser instead of the Playwright download.
const channel = process.env.PW_CHANNEL
const port = Number(process.env.WEB_PORT ?? 4173)
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 45_000 }, // the first statistical analysis on a cold server takes a while
  workers: process.env.CI ? 1 : 2,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list']],
  use: { baseURL: `http://127.0.0.1:${port}`, channel, screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  webServer: { command: `npx vite preview --host 127.0.0.1 --port ${port} --strictPort`, url: `http://127.0.0.1:${port}`, reuseExistingServer: true },
  projects: [
    { name: 'setup', testMatch: 'auth.setup.ts' },
    { name: 'desktop', testMatch: '*.spec.ts', use: { ...devices['Desktop Chrome'], channel, viewport: { width: 1440, height: 900 } }, dependencies: ['setup'] },
    { name: 'tablet', testMatch: /(layout|public)\.spec\.ts/, use: { ...devices['Desktop Chrome'], channel, viewport: { width: 834, height: 1112 }, hasTouch: true }, dependencies: ['setup'] },
    { name: 'mobile', testMatch: /(layout|public)\.spec\.ts/, use: { ...devices['Pixel 7'], channel }, dependencies: ['setup'] },
    { name: 'screenshots', testMatch: 'screenshots.ts', use: { ...devices['Desktop Chrome'], channel, viewport: { width: 1440, height: 900 } }, dependencies: ['setup'] },
  ],
})
