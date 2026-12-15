import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ApprovalPanel } from "../components/ApprovalPanel";
import { EvidenceView } from "../components/EvidenceView";
import { Markdown } from "../components/Markdown";
import { PlanView } from "../components/PlanView";
import { stateMessage, usageTotal } from "../components/RunDetailView";
import { buildRows } from "../components/SubagentView";
import { Timeline, describe as describeEvent } from "../components/Timeline";
import type { Approval, RunDetail, RunEvent } from "../types";
import { useRunStream } from "../useRunStream";
import { ApiError, errorText, OFFLINE_TEXT } from "../api";

const ev = (seq: number, type: string, payload: Record<string, unknown> = {}): RunEvent => ({
  seq, type, payload, created_at: "2026-12-12T01:00:00Z",
});

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

// ------------------------------------------------------------------ 안전한 Markdown
describe("Markdown (비신뢰 LLM 출력)", () => {
  it("원시 HTML을 DOM으로 만들지 않는다", () => {
    const { container } = render(
      <Markdown text={'# 제목\n\n<script>window.__x=1</script>\n\n<img src=x onerror="alert(1)">\n\n<b>굵게</b> 본문'} />,
    );
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("[onerror]")).toBeNull();
    expect(screen.getByRole("heading", { name: "제목" })).toBeInTheDocument();
  });

  it("javascript:·data: 링크를 무력화하고 외부 링크는 noopener", () => {
    const { container } = render(
      <Markdown text={"[나쁜](javascript:alert(1)) [데이터](data:text/html,x) [공단](https://www.kosha.or.kr/)"} />,
    );
    const links = [...container.querySelectorAll("a")];
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute("href")).toBe("https://www.kosha.or.kr/");
    expect(links[0].getAttribute("rel")).toBe("noopener noreferrer");
    expect(container.innerHTML).not.toContain("javascript:");
  });

  it("Markdown 이미지는 불러오지 않는다(추적 픽셀 차단)", () => {
    const { container } = render(<Markdown text={"![픽셀](https://evil.example/p.png)"} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/이미지: 픽셀/)).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ 상태 표시
const baseRun = (over: Partial<RunDetail>): RunDetail => ({
  run_id: "r1", event_id: "EVT-1", event_version: 1, status: "COMPLETED", path: "agent", decision: null,
  reason_code: null, decision_json: null, todos: null, gate: null, usage: null, error: null, trace: null,
  created_at: "2026-12-12T00:00:00Z", started_at: null, finished_at: null, event: null, approval: null,
  has_report: false, ...over,
});
const approval = (status: Approval["status"]): Approval => ({
  approval_id: "11111111-1111-1111-1111-111111111111", action_name: "send_review_request",
  action_args: { channel: "mock_email", subject: "비계 추락 위험 검토 요청", message: "본문" }, status, comment: null,
  created_at: "2026-12-12T00:00:00Z", decided_at: null, executed_at: null,
});

describe("stateMessage: UI 상태별 안내", () => {
  it.each([
    [baseRun({ status: "QUEUED" }), "info", "대기"],
    [baseRun({ status: "RUNNING" }), "info", "분석"],
    [baseRun({ status: "WAITING_APPROVAL", decision: "ACTION" }), "warn", "승인"],
    [baseRun({ decision: "SILENT", reason_code: "DUPLICATE_EVENT" }), "muted", "같은 내용의 이벤트"],
    [baseRun({ decision: "HOLD", reason_code: "NO_EVIDENCE" }), "warn", "보류"],
    [baseRun({ decision: "ACTION", approval: approval("REJECTED") }), "muted", "거절"],
    [baseRun({ decision: "ACTION", approval: approval("EXECUTED") }), "good", "Mock Outbox"],
    [baseRun({ status: "FAILED", error: { message: "BudgetExceeded" } }), "bad", "BudgetExceeded"],
  ])("%#", (run, kind, text) => {
    const m = stateMessage(run);
    expect(m.kind).toBe(kind);
    expect(m.text).toContain(text);
  });
});

describe("usageTotal", () => {
  it("같은 Budget의 누적 phase는 중복 합산하지 않고 resume만 더한다", () => {
    const t = usageTotal({
      initial: { model_calls: 10, tool_calls: 12, total_tokens: 1000 },
      nudge: { model_calls: 12, tool_calls: 13, total_tokens: 1300 },
      resume: { model_calls: 2, tool_calls: 1, total_tokens: 200 },
      model: "x",
    });
    expect(t).toEqual({ model_calls: 14, tool_calls: 14, total_tokens: 1500 });
    expect(usageTotal(null)).toBeNull();
  });
});

// ------------------------------------------------------------------ 타임라인·계획·Subagent
describe("Timeline / Plan / Subagent", () => {
  const events = [
    ev(1, "run_queued", { event_id: "EVT-SCF-001", version: 1 }),
    ev(2, "plan_updated", { todos: [{ content: "이벤트 확인", status: "completed" }, { content: "근거 조사", status: "in_progress" }] }),
    ev(3, "subagent_started", { agent: "coordinator", subagent: "research-analyst", description: "비계 추락 근거 조사" }),
    ev(4, "tool_started", { agent: "research-analyst", tool: "search_safety_documents" }),
    ev(5, "evidence_retrieved", { query: "비계 추락", count: 5, top_score: 0.71 }),
    ev(6, "subagent_completed", { agent: "coordinator", subagent: "research-analyst", ms: 4200, status: "success", result_preview: "EVIDENCE: ..." }),
    ev(7, "decision_made", { decision: "ACTION", reason_code: "ASSESSMENT_GAP" }),
  ];

  it("이벤트를 순서대로 한국어로 표시한다", () => {
    render(<Timeline events={events} />);
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(7);
    expect(items[0]).toHaveTextContent("실행 대기열 등록");
    expect(items[6]).toHaveTextContent("기존 평가에 공백");
    expect(describeEvent(events[4])).toContain("5건");
  });

  it("빈 타임라인 상태", () => {
    render(<Timeline events={[]} />);
    expect(screen.getByText(/아직 기록된 실행 이벤트가 없습니다/)).toBeInTheDocument();
  });

  it("최신 계획을 진행률과 함께 보여 준다", () => {
    render(<PlanView events={events} finalTodos={null} path="agent" />);
    expect(screen.getByText(/진행 1\/2/)).toBeInTheDocument();
    expect(screen.getByText("근거 조사")).toBeInTheDocument();
  });

  it("결정론적 실행은 계획이 없다고 안내", () => {
    render(<PlanView events={[]} finalTodos={null} path="deterministic" />);
    expect(screen.getByText(/모델 호출 0회/)).toBeInTheDocument();
  });

  it("Subagent별 도구 호출과 소요 시간을 묶는다", () => {
    const rows = buildRows(events);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ name: "research-analyst", status: "done", ms: 4200, tools: ["search_safety_documents"] });
  });
});

// ------------------------------------------------------------------ 승인
describe("ApprovalPanel", () => {
  it("대기 중이면 승인 시 X-User-Id와 의견을 담아 POST한다", async () => {
    const fetchMock = vi.fn(() => json({ status: "APPROVED" }, 202));
    vi.stubGlobal("fetch", fetchMock);
    const onDecided = vi.fn();
    render(<ApprovalPanel user="u-construction" approval={approval("PENDING_APPROVAL")} onDecided={onDecided} />);
    expect(screen.getByText(/실제로 전송되지 않음/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/검토 의견/), "확인함");
    await userEvent.click(screen.getByRole("button", { name: /승인하고 발송/ }));
    await waitFor(() => expect(onDecided).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/approvals/11111111-1111-1111-1111-111111111111/approve");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-User-Id")).toBe("u-construction");
    expect(JSON.parse(String(init.body))).toEqual({ comment: "확인함" });
  });

  it("이미 결정된 요청이면 버튼이 없다", () => {
    render(<ApprovalPanel user="u" approval={approval("EXECUTED")} onDecided={() => {}} />);
    expect(screen.queryByRole("button", { name: /승인/ })).toBeNull();
    expect(screen.getByText(/이미 처리된 요청/)).toBeInTheDocument();
  });

  it("중복 결정(409)은 서버 메시지를 보여 주고 상태를 다시 읽는다", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({ error: { code: "ALREADY_DECIDED", message: "이미 결정된 승인 건입니다." } }, 409)));
    const onDecided = vi.fn();
    render(<ApprovalPanel user="u" approval={approval("PENDING_APPROVAL")} onDecided={onDecided} />);
    await userEvent.click(screen.getByRole("button", { name: "거절" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ALREADY_DECIDED");
    expect(onDecided).toHaveBeenCalled();
  });

  it("대체된 요청(409 SUPERSEDED)은 상태별 코드와 서버 메시지를 보여 준다 (#325)", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json({ error: { code: "SUPERSEDED", message: "현재 상태 SUPERSEDED에서는 결정할 수 없습니다." } }, 409)));
    const onDecided = vi.fn();
    render(<ApprovalPanel user="u" approval={approval("PENDING_APPROVAL")} onDecided={onDecided} />);
    await userEvent.click(screen.getByRole("button", { name: "거절" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("현재 상태 SUPERSEDED에서는 결정할 수 없습니다.");
    expect(alert).toHaveTextContent("(SUPERSEDED)");
    expect(onDecided).toHaveBeenCalled();
  });

  it("승인 요청이 없는 실행", () => {
    render(<ApprovalPanel user="u" approval={null} onDecided={() => {}} />);
    expect(screen.getByText(/승인 요청이 없습니다/)).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ 근거
describe("EvidenceView", () => {
  it("인용 근거만 필터링하고 발췌는 텍스트로만 렌더링", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json([
      { chunk_id: "D01-p001-c00", rank: 1, score: 0.7, query: "q", document_id: "D01", page: 1, text: "<b>발췌</b> 내용",
        title: "문서1", publisher: "공단", category: "guide", source_url: "javascript:alert(1)", cited: true },
      { chunk_id: "D02-p002-c00", rank: 2, score: 0.6, query: "q", document_id: "D02", page: 2, text: "다른 내용",
        title: "문서2", publisher: null, category: null, source_url: "https://example.org/a.pdf", cited: false },
    ])));
    const { container } = render(<EvidenceView user="u" runId="r" refreshKey={0} />);
    expect(await screen.findByText("D01-p001-c00")).toBeInTheDocument();
    expect(container.querySelector(".excerpt b")).toBeNull();
    expect(screen.getByText(/<b>발췌<\/b>/)).toBeInTheDocument();
    expect(container.innerHTML).not.toContain("javascript:");
    await userEvent.click(screen.getByRole("checkbox"));
    expect(screen.queryByText("D02-p002-c00")).toBeNull();
  });
});

// ------------------------------------------------------------------ SSE 훅
class FakeES {
  static all: FakeES[] = [];
  listeners: Record<string, ((m: MessageEvent) => void)[]> = {};
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeES.all.push(this);
  }
  addEventListener(t: string, f: (m: MessageEvent) => void) {
    (this.listeners[t] ??= []).push(f);
  }
  emit(t: string, data: unknown) {
    this.listeners[t]?.forEach((f) => f({ data: JSON.stringify(data) } as MessageEvent));
  }
  close() {
    this.closed = true;
  }
}

function StreamProbe({ live, nonce = 0 }: { live: boolean | null; nonce?: number }) {
  const { events, state, reconnects } = useRunStream("u-construction", "run-1", live, undefined, nonce);
  return (
    <div>
      <span data-testid="seqs">{events.map((e) => e.seq).join(",")}</span>
      <span data-testid="state">{state}</span>
      <span data-testid="re">{reconnects}</span>
    </div>
  );
}

describe("useRunStream", () => {
  beforeEach(() => {
    FakeES.all = [];
    vi.stubGlobal("EventSource", FakeES);
  });

  it("REST로 따라잡은 뒤 마지막 seq부터 SSE, 중복 seq 제거, 끊기면 마지막 seq로 재연결", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.stubGlobal("fetch", vi.fn(() => json([ev(1, "run_queued"), ev(2, "run_started")])));
    render(<StreamProbe live />);
    await waitFor(() => expect(FakeES.all).toHaveLength(1));
    expect(FakeES.all[0].url).toBe("/api/runs/run-1/stream?user=u-construction&after=2");
    act(() => {
      FakeES.all[0].onopen?.();
      FakeES.all[0].emit("tool_started", ev(3, "tool_started"));
      FakeES.all[0].emit("tool_started", ev(3, "tool_started")); // 중복
      FakeES.all[0].onerror?.();
    });
    expect(screen.getByTestId("seqs")).toHaveTextContent("1,2,3");
    expect(screen.getByTestId("state")).toHaveTextContent("reconnecting");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(FakeES.all).toHaveLength(2);
    expect(FakeES.all[1].url).toContain("after=3");
    act(() => {
      FakeES.all[1].emit("tool_started", ev(3, "tool_started")); // 재연결 후 재전송돼도 1번만
      FakeES.all[1].emit("run_completed", ev(4, "run_completed"));
      FakeES.all[1].emit("stream_end", { status: "COMPLETED" });
    });
    expect(screen.getByTestId("seqs")).toHaveTextContent("1,2,3,4");
    expect(screen.getByTestId("state")).toHaveTextContent("ended");
    expect(screen.getByTestId("re")).toHaveTextContent("1");
    expect(FakeES.all[1].closed).toBe(true);
    vi.useRealTimers();
  });

  it("실행 상태를 모르면(live=null) 조회하지 않고, 상태를 알면 한 번만 조회한다(D-09)", async () => {
    const f = vi.fn(() => json([ev(1, "run_completed")]));
    vi.stubGlobal("fetch", f);
    const { rerender } = render(<StreamProbe live={null} />);
    await act(async () => {});
    expect(f).not.toHaveBeenCalled();
    expect(screen.getByTestId("state")).toHaveTextContent("loading");
    rerender(<StreamProbe live={false} />);
    await waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("ended"));
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("재연결 한도를 넘겨 error가 되면 nonce 변경(다시 시도)으로 새로 구독한다(D-09)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.stubGlobal("fetch", vi.fn(() => json([ev(1, "run_started")])));
    const { rerender } = render(<StreamProbe live />);
    await waitFor(() => expect(FakeES.all).toHaveLength(1));
    for (let i = 0; i < 9; i++) {
      act(() => FakeES.all[FakeES.all.length - 1].onerror?.());
      await act(async () => {
        await vi.advanceTimersByTimeAsync(9000);
      });
    }
    expect(screen.getByTestId("state")).toHaveTextContent("error");
    const before = FakeES.all.length;
    rerender(<StreamProbe live nonce={1} />);
    await waitFor(() => expect(FakeES.all.length).toBe(before + 1));
    vi.useRealTimers();
  });

  it("종료된 실행은 SSE를 열지 않는다", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json([ev(1, "run_completed")])));
    render(<StreamProbe live={false} />);
    await waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("ended"));
    expect(FakeES.all).toHaveLength(0);
  });
});

// ------------------------------------------------------------------ 앱 초기 상태
describe("App", () => {
  it("프로필 미선택 초기 상태와 준비 상태 표시", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) =>
      url.endsWith("/profiles")
        ? json([{ user_id: "u-construction", display_name: "건설현장 안전관리자 (합성)", industry: "construction" }])
        : json({ status: "ready", database: { chunks: 790 }, llm_configured: true, chat_model: "m", embedding_model: "e",
            langsmith_tracing: false, langsmith_project: null })));
    render(<App />);
    expect(await screen.findByText("사용자 프로필을 선택하세요")).toBeInTheDocument();
    expect(screen.getByTestId("readybar")).toHaveTextContent("청크 790개");
    expect(screen.getByRole("button", { name: "대시보드" })).toBeDisabled();
  });

  it("백엔드가 꺼져 있으면 오류 안내", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("fetch failed"))));
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("백엔드가 실행 중인지");
  });
});

// ------------------------------------------------------------------ 오류 문구 (#325)
describe("errorText: 프록시 502·503·504", () => {
  it("본문 없는 502·503·504(백엔드 꺼짐)는 연결 안내 문구", () => {
    for (const st of [502, 503, 504]) {
      const text = errorText(new ApiError(st, `HTTP_${st}`, "Bad Gateway"));
      expect(text).toContain(OFFLINE_TEXT);
      expect(text).not.toContain("Bad Gateway");
      expect(text).toContain(`HTTP_${st}`);
    }
  });

  it("서버가 JSON 오류 코드를 준 503은 서버 메시지를 그대로 쓴다", () => {
    expect(errorText(new ApiError(503, "DB_UNAVAILABLE", "DB 연결 실패"))).toBe("DB 연결 실패 (DB_UNAVAILABLE)");
  });

  it("다른 HTTP 오류와 네트워크 오류는 기존 문구", () => {
    expect(errorText(new ApiError(500, "HTTP_500", "Internal Server Error"))).toBe("Internal Server Error (HTTP_500)");
    expect(errorText(new TypeError("Failed to fetch"))).toBe(OFFLINE_TEXT);
  });

  it("실제 fetch 502(본문 비JSON)도 같은 안내로 이어진다", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response("<html>Bad Gateway</html>", { status: 502, statusText: "Bad Gateway" }))));
    const { api } = await import("../api");
    const err = await api.ready().catch((e: unknown) => e);
    expect(errorText(err)).toBe(`${OFFLINE_TEXT} (HTTP_502)`);
  });
});
