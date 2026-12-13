import { defineConfig } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * 4교시 화면 점검(scripts\check-ui.ps1이 실행). 서버는 스크립트가 먼저 띄운다(오프라인 모드, 외부 API 호출 없음).
 * 주소: SS01_E2E_URL (기본 http://127.0.0.1:5173)
 */
const HERE = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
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
  outputDir: path.resolve(HERE, "../outputs/ui-check"),
});
