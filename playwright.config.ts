import { defineConfig, devices } from '@playwright/test';

const isWindows = process.platform === 'win32';

export default defineConfig({
  testDir: './e2e',
  timeout: 30000,
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:5004',
    viewport: { width: 1280, height: 720 },
  },
  webServer: {
    command: isWindows
      ? '.venv\\Scripts\\python.exe run_server.py'
      : 'python run_server.py',
    port: 5004,
    timeout: 120000,
    reuseExistingServer: !process.env.CI,
    env: {
      API_RELOAD: 'false',
      APP_ENV: 'development',
    },
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
