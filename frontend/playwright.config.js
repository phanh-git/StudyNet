// Test giao diện end-to-end cho trợ lý học tập (plan §15.4).
// Yêu cầu: Postgres (docker compose), Spring :8080, rag-service :8001, worker đang chạy và corpus đã nạp
// (cd rag-service && python -m eval.seed_eval_corpus --wait). Vite dev server được tự khởi động nếu chưa chạy.
//
//   npx playwright install --with-deps chromium   # lần đầu
//   npm run test:e2e
import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  outputDir: './e2e/.results',
  timeout: 120_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1, // tuần tự: tránh vượt giới hạn request/phút của LLM
  reporter: [['list'], ['html', { outputFolder: 'e2e/.report', open: 'never' }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173',
    headless: true,
    locale: 'vi-VN',
    timezoneId: 'Asia/Ho_Chi_Minh',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    command: 'npm run dev -- --port 5173 --strictPort',
    url: 'http://localhost:5173',
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
