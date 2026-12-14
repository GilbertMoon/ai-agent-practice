import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * (선택 심화) 승인 상세 링크 흐름 — 오프라인 대본 모델. 기본 화면 점검(check-ui)과 따로 실행한다:
 *   npx playwright test --config playwright.advanced.config.ts
 * 알림 링크로 열기(조회만, 상태 불변) → 요청 번호 조회 → 다른 계정 차단 → 상세에서 승인 → Mock Outbox,
 * 두 번째 요청은 거절. 알림이 relay 모드면 알림 상태가 SENT/PREVIEW 중 하나로 화면에 보인다.
 * 실제 Slack 수신을 확인하지 않는다(중계 서버가 시험 모드면 게시하지 않는다).
 */
test.describe.configure({ mode: "serial" });

const OWNER = "u-construction";
const OTHER = "u-logistics";

async function selectUser(page: Page, user: string) {
  await page.goto("/");
  await page.locator("#profile-select").selectOption(user);
  await expect(page.getByRole("heading", { name: /이벤트 수신함/ })).toBeVisible();
}

async function receive(page: Page, file: string) {
  await page.getByRole("button", { name: `${file} 수신` }).click();
  await expect(page.locator(".run-detail")).toBeVisible();
  await expect(page.locator(".run-detail")).toHaveAttribute("data-status", "WAITING_APPROVAL", { timeout: 60_000 });
}

async function pendingFor(request: APIRequestContext, eventId: string) {
  const r = await request.get("/api/approvals", { headers: { "X-User-Id": OWNER } });
  expect(r.ok()).toBeTruthy();
  const rows = (await r.json()) as Array<Record<string, string>>;
  const row = rows.find((x) => x.status === "PENDING_APPROVAL" && (x.event_id ?? "").startsWith(eventId));
  expect(row, `${eventId} 승인 대기 없음`).toBeTruthy();
  return row!;
}

async function statusOf(request: APIRequestContext, approvalId: string) {
  const r = await request.get(`/api/approvals/${approvalId}`, { headers: { "X-User-Id": OWNER } });
  return ((await r.json()) as { approval: { status: string } }).approval.status;
}

test("알림 링크로 연 상세 화면은 조회만 한다(상태 불변)", async ({ page, request }) => {
  await selectUser(page, OWNER);
  await receive(page, "E01_scaffold_fall_v1.json");
  const a = await pendingFor(request, "EVT-SCF-001");
  expect(a.request_ref).toMatch(/^R-[0-9A-F]{6}$/);

  await page.goto(`/approvals/${a.approval_id}`);                       // 알림의 '상세 검토 열기' 링크
  const detail = page.getByTestId("approval-detail");
  await expect(detail).toContainText(a.request_ref);
  await expect(page.getByTestId("approval-expiry")).toContainText("만료");
  await expect(page.getByTestId("approval-notification")).not.toContainText("알림 기록 없음");
  await page.reload();
  await expect(detail).toBeVisible();
  expect(await statusOf(request, a.approval_id)).toBe("PENDING_APPROVAL");
});

test("요청 번호로 찾기, 다른 계정은 볼 수 없다", async ({ page, request }) => {
  const a = await pendingFor(request, "EVT-SCF-001");
  await selectUser(page, OWNER);
  await page.getByRole("button", { name: /승인함/ }).first().click();
  await page.getByRole("textbox", { name: "요청 번호", exact: true }).fill(a.request_ref);
  await page.getByRole("button", { name: "요청 번호로 열기" }).click();
  await expect(page).toHaveURL(new RegExp(`/approvals/${a.approval_id}$`));
  await expect(page.getByTestId("approval-detail")).toContainText(a.request_ref);

  await selectUser(page, OTHER);
  await page.goto(`/approvals/${a.approval_id}`);
  await expect(page.getByRole("heading", { name: "승인 요청을 찾을 수 없습니다" })).toBeVisible();
  const r = await request.post(`/api/approvals/${a.approval_id}/approve`, { headers: { "X-User-Id": OTHER }, data: {} });
  expect(r.status()).toBe(404);
  expect(await statusOf(request, a.approval_id)).toBe("PENDING_APPROVAL");
});

test("상세 화면에서 승인 → Mock Outbox, 다시 열면 처리 완료", async ({ page, request }) => {
  const a = await pendingFor(request, "EVT-SCF-001");
  await selectUser(page, OWNER);
  await page.goto(`/approvals/${a.approval_id}`);
  await page.locator("#detail-comment").fill("상세 화면 점검: 현장 확인");
  await page.getByRole("button", { name: /승인하고 발송/ }).click();
  await expect.poll(() => statusOf(request, a.approval_id), { timeout: 60_000 }).toBe("EXECUTED");
  await page.reload();
  await expect(page.getByTestId("approval-closed")).toContainText("이미 처리된 요청");
  await expect(page.getByTestId("approval-detail")).toContainText("상세 화면 점검: 현장 확인");
});

test("정정 이벤트로 생긴 새 요청은 상세 화면에서 거절 → 발송 없음", async ({ page, request }) => {
  await selectUser(page, OWNER);
  await receive(page, "E08_scaffold_fall_v2_material_correction.json");
  const a = await pendingFor(request, "EVT-SCF-001");
  await page.goto(`/approvals/${a.approval_id}`);
  await page.locator("#detail-comment").fill("이미 조치함");
  await page.getByRole("button", { name: "거절" }).click();
  await expect.poll(() => statusOf(request, a.approval_id), { timeout: 60_000 }).toBe("REJECTED");
});
