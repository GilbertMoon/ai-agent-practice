// 승인 상세(/approvals/{요청 ID}): 열기는 조회만, 본인 요청만, 만료·정정 시 버튼 없음, 명시적 POST로만 결정.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { approvalIdFromPath } from "../App";
import { ApprovalDetailView } from "../components/ApprovalDetailView";
import { ApprovalPanel } from "../components/ApprovalPanel";
import type { Approval } from "../types";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const ID = "1a2b3c4d-0000-4000-8000-000000000001";
const detail = (over: Record<string, unknown> = {}) => ({
  approval: { approval_id: ID, run_id: "r1", event_id: "EVT-SCF-001", event_version: 1, action_name: "send_review_request",
              action_args: { channel: "email", subject: "비계 점검 요청", message: "점검 바랍니다" }, status: "PENDING_APPROVAL",
              comment: null, created_at: "2026-12-14T00:00:00Z", decided_at: null, executed_at: null,
              expires_at: "2026-12-15T00:00:00Z", request_ref: "R-1A2B3C" },
  validity: { ok: true, code: "OK", message: "승인할 수 있습니다." },
  run: { run_id: "r1", status: "WAITING_APPROVAL", decision: "ACTION", reason_code: "ASSESSMENT_GAP",
         decision_json: { reason_summary: "단부 난간 점검 필요" }, created_at: "2026-12-14T00:00:00Z", finished_at: null },
  event: { event_id: "EVT-SCF-001", version: 1, title: "비계 추락", hazard_types: ["추락"] },
  latest_event_version: 1,
  report: { markdown: "## 1. 이벤트 개요\n본문", validation: { status: "PASS" } },
  notification: { request_ref: "R-1A2B3C", mode: "preview", status: "PREVIEW", attempts: 0, last_error: null,
                  created_at: "2026-12-14T00:00:00Z", sent_at: null },
  approver_pin_required: false,
  ...over,
});

function stubFetch(handler: (url: string, init?: RequestInit) => Response) {
  const f = vi.fn((url: string, init?: RequestInit) => Promise.resolve(handler(url, init)));
  vi.stubGlobal("fetch", f);
  return f;
}
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("승인 상세 화면", () => {
  it("알림 링크 경로에서 요청 ID만 읽고, 형식이 틀리면 null", () => {
    expect(approvalIdFromPath(`/approvals/${ID}`)).toBe(ID);
    expect(approvalIdFromPath(`/approvals/${ID.toUpperCase()}/`)).toBe(ID);
    expect(approvalIdFromPath("/approvals/latest")).toBeNull();
    expect(approvalIdFromPath("/")).toBeNull();
  });

  it("열기는 GET만 하고, 만료 시각·알림 상태·보고서를 보여 준다", async () => {
    const f = stubFetch(() => json(detail()));
    render(<ApprovalDetailView user="u-construction" approvalId={ID} onOpenRun={() => {}} onClose={() => {}} />);
    expect(await screen.findByText(/승인 요청 R-1A2B3C/)).toBeInTheDocument();
    expect(screen.getByTestId("approval-expiry").textContent).toMatch(/만료/);
    expect(screen.getByTestId("approval-notification").textContent).toMatch(/미리보기/);
    expect(f.mock.calls.every(([, init]) => !init || !init.method || init.method === "GET")).toBe(true);
    expect(screen.getByRole("button", { name: /승인하고 발송/ })).toBeEnabled();
  });

  it("다른 사용자·없는 요청은 '찾을 수 없음'이고 다른 요청으로 바꾸지 않는다", async () => {
    const f = stubFetch(() => json({ error: { code: "NOT_FOUND", message: "없음" } }, 404));
    render(<ApprovalDetailView user="u-logistics" approvalId={ID} onOpenRun={() => {}} onClose={() => {}} />);
    expect(await screen.findByText("승인 요청을 찾을 수 없습니다")).toBeInTheDocument();
    expect(f).toHaveBeenCalledTimes(1);
    expect(String(f.mock.calls[0][0])).toContain(ID);
  });

  it("만료·정정으로 무효이면 결정 버튼이 없다", async () => {
    stubFetch(() => json(detail({ validity: { ok: false, code: "STALE_VERSION", message: "정정(v2) 도착으로 무효" } })));
    render(<ApprovalDetailView user="u-construction" approvalId={ID} onOpenRun={() => {}} onClose={() => {}} />);
    expect(await screen.findByText("정정(v2) 도착으로 무효")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /승인하고 발송/ })).toBeNull();
    expect(screen.getByTestId("approval-closed")).toBeInTheDocument();
  });

  it("승인 버튼은 명시적 POST를 보내고, PIN이 필요하면 헤더로 보낸다", async () => {
    const f = stubFetch((_url, init) =>
      init?.method === "POST" ? json({ status: "APPROVED" }, 202) : json(detail({ approver_pin_required: true })));
    render(<ApprovalDetailView user="u-construction" approvalId={ID} onOpenRun={() => {}} onClose={() => {}} />);
    fireEvent.change(await screen.findByLabelText(/승인 확인 PIN/), { target: { value: "4821" } });
    fireEvent.click(screen.getByRole("button", { name: /승인하고 발송/ }));
    await waitFor(() => expect(f.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true));
    const [url, init] = f.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(String(url)).toBe(`/api/approvals/${ID}/approve`);
    expect(new Headers(init!.headers).get("X-Approver-Pin")).toBe("4821");
    expect(new Headers(init!.headers).get("X-User-Id")).toBe("u-construction");
  });
});

describe("실행 화면 승인 패널 + 승인 PIN(선택)", () => {
  it("PIN이 필요하다는 403을 받으면 PIN 칸을 보여 주고, 다음 요청에 헤더로 보낸다", async () => {
    const posts: RequestInit[] = [];
    stubFetch((_url, init) => {
      posts.push(init!);
      return posts.length === 1
        ? json({ error: { code: "APPROVER_PIN_REQUIRED", message: "승인 PIN이 필요합니다." } }, 403)
        : json({ status: "APPROVED" }, 202);
    });
    const onDecided = vi.fn();
    const a = detail().approval as unknown as Approval;
    render(<ApprovalPanel user="u-construction" approval={a} onDecided={onDecided} />);
    expect(screen.queryByLabelText(/승인 확인 PIN/)).toBeNull();          // 기본: PIN 칸 없음
    fireEvent.click(screen.getByRole("button", { name: /승인하고 발송/ }));
    fireEvent.change(await screen.findByLabelText(/승인 확인 PIN/), { target: { value: "4821" } });
    fireEvent.click(screen.getByRole("button", { name: /승인하고 발송/ }));
    await waitFor(() => expect(posts.length).toBe(2));
    expect(new Headers(posts[0].headers).get("X-Approver-Pin")).toBeNull();
    expect(new Headers(posts[1].headers).get("X-Approver-Pin")).toBe("4821");
  });
});
