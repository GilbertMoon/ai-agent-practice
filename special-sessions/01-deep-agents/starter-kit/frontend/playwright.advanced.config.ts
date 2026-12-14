import { defineConfig } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * (선택 심화) 승인 상세 링크 흐름 점검. 기본 화면 점검(playwright.config.ts, check-ui.ps1)과 따로 돈다.
 * 오프라인 백엔드·프런트엔드를 먼저 띄운 뒤: npx playwright test --config playwright.advanced.config.ts
 * 주소: SS01_E2E_URL (기본 http://127.0.0.1:5173)
 */
const HERE = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  testDir: "./e2e-advanced",
  timeout: 120_000,
  expect: { timeout: 20_000 },
  workers: 1,
  fullyParallel: false,
  reporter: [["list"]],
  use: {
    baseURL: process.env.SS01_E2E_URL ?? "http://127.0.0.1:5173",
    viewport: { width: 1440, height: 960 },
    locale: "ko-KR",
    screenshot: "only-on-failure",
  },
  outputDir: path.resolve(HERE, "../outputs/ui-check-advanced"),
});
