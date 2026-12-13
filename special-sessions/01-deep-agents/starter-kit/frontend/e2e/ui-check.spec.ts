import { expect, test, type Page } from "@playwright/test";

/**
 * 4교시 통합 화면 점검(오프라인 대본 모델). 판단 품질이 아니라 FastAPI + React 연결을 본다:
 * 이벤트 수신 → SSE 실시간 타임라인 → 승인 대기(HITL) → 승인 → Mock Outbox, 보고서 출처 절, 중복 SILENT.
 */
test.describe.configure({ mode: "serial" });

async function selectUser(page: Page, user: string) {
  await page.goto("/");
  await page.locator("#profile-select").selectOption(user);
  await expect(page.getByRole("heading", { name: /이벤트 수신함/ })).toBeVisible();
}

async function receive(page: Page, file: string) {
  await page.getByRole("button", { name: `${file} 수신` }).click();
  await expect(page.locator(".run-detail")).toBeVisible();
}

async function tab(page: Page, name: string) {
  await page.getByRole("tab", { name: new RegExp(`^${name}`) }).click();
}

test("화면이 열리고 오프라인 모드가 표시된다", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("사용자 프로필을 선택하세요")).toBeVisible();
  await expect(page.getByTestId("readybar")).toContainText("오프라인 데모 모드");
});

test("E01 수신 → SSE 타임라인 → 승인 대기 → 승인 → Mock Outbox (TODO 4-1·4-2·4-3·4-4)", async ({ page }) => {
  await selectUser(page, "u-construction");
  await receive(page, "E01_scaffold_fall_v1.json");
  await expect(page.locator(".tl-item").first()).toBeVisible();                       // TODO 4-2 SSE
  await expect(page.locator(".run-detail")).toHaveAttribute("data-status", "WAITING_APPROVAL");

  await tab(page, "계획");
  await expect(page.locator(".todo").first()).toBeVisible();                          // write_todos
  await tab(page, "Subagent");
  await expect(page.locator(".subagent")).toHaveCount(2);                             // TODO 3-3
  await tab(page, "보고서");
  await expect(page.locator(".markdown")).toContainText("9. 출처");                    // TODO 4-4
  await expect(page.locator(".markdown")).not.toContainText("미구현");

  await tab(page, "승인");
  await page.getByLabel(/검토 의견/).fill("화면 점검: 작업 전 비계 점검 후 공유");
  await page.getByRole("button", { name: /승인하고 발송/ }).click();                   // TODO 4-3 → 4-1
  await expect(page.getByTestId("state-message")).toContainText("Mock Outbox", { timeout: 30_000 });
  await expect(page.locator(".run-detail")).toHaveAttribute("data-status", "COMPLETED");
});

test("같은 내용 재게시는 모델 호출 없이 SILENT (TODO 3-1)", async ({ page }) => {
  await selectUser(page, "u-construction");
  await receive(page, "E03_scaffold_fall_duplicate_post.json");
  await expect(page.getByTestId("state-message")).toContainText("같은 내용의 이벤트");
  await expect(page.getByTestId("usage")).toContainText("모델 호출 0회");
});
