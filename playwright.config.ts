import { defineConfig, devices } from '@playwright/test';

const isWindows = process.platform === 'win32';

export default defineConfig({
  testDir: './e2e',
  timeout: 30000,
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:5002',
    viewport: { width: 1280, height: 720 },
  },
  webServer: {
    command: isWindows
      ? '.venv\\Scripts\\python.exe run_server.py'
      : 'python run_server.py',
    port: 5002,
    timeout: 120000,
    reuseExistingServer: !process.env.CI,
    env: {
      API_RELOAD: 'false',
      APP_ENV: 'development',
      // Simulations exécutées dans le processus API (pas de broker Redis/Celery
      // en CI) : requis par les specs qui lancent un calcul SWMM.
      CELERY_TASK_ALWAYS_EAGER: 'true',
    },
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
