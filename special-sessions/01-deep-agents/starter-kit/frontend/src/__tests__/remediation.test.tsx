// R01 수정 사항 회귀 테스트(D-01·D-02·D-07, report_saved 이벤트)
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModeBadge } from "../components/Badges";
import { RunDetailView } from "../components/RunDetailView";
import { RunList } from "../components/RunList";
import { describe as describeEvent } from "../components/Timeline";
import type { RunDetail, RunSummary } from "../types";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

const RUN: RunDetail = {
  run_id: "r1", event_id: "EVT-SCF-001", event_version: 1, status: "COMPLETED", path: "agent", decision: "SILENT",
  reason_code: "NOT_RELEVANT", decision_json: null, todos: null, gate: null,
  usage: { agent_mode: "fixture", initial: { model_calls: 3, tool_calls: 4, total_tokens: 0 } }, error: null, trace: null,
  created_at: "2026-12-12T01:00:00Z", started_at: null, finished_at: null,
  event: { title: "비계 추락", synthetic: true, summary: "작업발판 단부에서 추락", hazard_types: ["추락", "낙하"] },
  approval: null, has_report: true,
};

describe("실행 모드 표시 (D-01)", () => {
  it("fixture는 '오프라인 Fixture' 배지, live는 'Live LLM', 모드 없음(결정론적)은 표시 안 함", () => {
    const { rerender } = render(<ModeBadge mode="fixture" />);
    expect(screen.getByTestId("mode-badge")).toHaveTextContent("오프라인 Fixture");
    rerender(<ModeBadge mode="live" />);
    expect(screen.getByTestId("mode-badge")).toHaveTextContent("Live LLM");
    rerender(<ModeBadge mode={null} />);
    expect(screen.queryByTestId("mode-badge")).toBeNull();
  });

  it("처리 이력 목록에 실행별 모드 배지와 aria-current가 붙는다", () => {
    const runs: RunSummary[] = [
      { run_id: "a", event_id: "E1", event_version: 1, status: "COMPLETED", path: "agent", decision: "ACTION",
        reason_code: null, created_at: "2026-12-12T01:00:00Z", finished_at: null, title: "A", approval_status: null,
        agent_mode: "fixture" },
      { run_id: "b", event_id: "E2", event_version: 1, status: "COMPLETED", path: "deterministic", decision: "SILENT",
        reason_code: null, created_at: "2026-12-12T01:00:00Z", finished_at: null, title: "B", approval_status: null,
        agent_mode: null },
    ];
    render(<RunList runs={runs} selected="a" onSelect={() => {}} />);
    expect(screen.getAllByTestId("mode-badge")).toHaveLength(1);
    expect(screen.getByRole("button", { name: /^A/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("button", { name: /^B/ })).not.toHaveAttribute("aria-current");
  });
});

describe("실행 상세 (D-02·D-07)", () => {
  function mount() {
    vi.stubGlobal("fetch", vi.fn((url: string) => (String(url).includes("/events") ? json([]) : json(RUN))));
    render(<RunDetailView user="kim-scaffold" runId="r1" onChanged={() => {}} />);
  }

  it("이벤트 원문(요약·위험 유형)과 합성 데이터 표시, 실행 모드 배지를 보여 준다", async () => {
    mount();
    const original = await screen.findByTestId("event-original");
    expect(original).toHaveTextContent("교육용 합성 데이터");
    expect(original).toHaveTextContent("작업발판 단부에서 추락");
    expect(original).toHaveTextContent("추락, 낙하");
    expect(screen.getByTestId("mode-badge")).toHaveTextContent("오프라인 Fixture");
  });

  it("fixture 실행의 토큰은 합성 값으로 표시한다(R03 F2-08)", async () => {
    mount();
    expect(await screen.findByTestId("usage")).toHaveTextContent("합성 토큰");
    expect(screen.getByTestId("usage")).toHaveTextContent("실제 사용량 아님");
  });

  it("탭은 aria-controls/aria-labelledby로 연결되고 화살표 키로 이동한다", async () => {
    mount();
    const first = await screen.findByRole("tab", { name: "타임라인" });
    expect(first).toHaveAttribute("aria-controls", "run-tabpanel");
    expect(first).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("tab", { name: "계획" })).toHaveAttribute("tabindex", "-1");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", "tab-timeline");
    fireEvent.keyDown(first, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "계획" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "계획" })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("tab", { name: "계획" }), { key: "End" });
    expect(screen.getByRole("tab", { name: /승인/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(screen.getByRole("tab", { name: /승인/ }), { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "타임라인" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("report_saved 이벤트", () => {
  it("서버 보고서 저장과 인용 검증 결과를 설명한다", () => {
    expect(describeEvent({ seq: 1, type: "report_saved", payload: { agent: "server", validation: "PASS" },
                           created_at: "2026-12-12T01:00:00Z" })).toBe("서버가 최종 보고서 저장 · 인용 검증 PASS");
  });
});
