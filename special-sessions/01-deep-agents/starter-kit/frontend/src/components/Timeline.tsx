import { EVENT_LABEL, REASON_LABEL, SUBAGENT_LABEL, label } from "../labels";
import type { RunEvent } from "../types";
import { Empty } from "./Badges";

type P = Record<string, unknown>;
const s = (v: unknown) => (v === null || v === undefined ? "" : String(v));

/** 이벤트 한 줄 설명. 내부 추론(chain-of-thought)은 저장·표시하지 않고, 도구·파일·판단 같은 관찰 가능한 사실만 보여 준다. */
export function describe(e: RunEvent): string {
  const p = e.payload as P;
  switch (e.type) {
    case "run_queued":
    case "run_started":
      return `${s(p.event_id)} v${s(p.version)}${p.path ? ` · 경로: ${p.path === "agent" ? "에이전트" : "결정론적 사전 판정"}` : ""}`;
    case "plan_updated":
      return `Todo ${(p.todos as unknown[] | undefined)?.length ?? 0}개`;
    case "subagent_started":
    case "subagent_completed":
      return `${label(SUBAGENT_LABEL, s(p.subagent))}${p.ms !== undefined ? ` · ${(Number(p.ms) / 1000).toFixed(1)}초` : ""}${p.status === "error" ? " · 오류" : ""}`;
    case "tool_started":
      return `${s(p.agent)} → ${s(p.tool)}`;
    case "tool_completed":
      return `${s(p.agent)} → ${s(p.tool)} · ${s(p.ms)}ms${p.status === "error" ? " · 오류" : ""}`;
    case "tool_blocked":
      return `${s(p.agent)} → ${s(p.tool)} 차단: ${s(p.code)}`;
    case "evidence_retrieved":
      return `"${s(p.query)}" → ${s(p.count)}건${p.top_score != null ? ` (최고 ${Number(p.top_score).toFixed(3)})` : ""}`;
    case "file_created":
    case "file_updated":
      return `${s(p.agent)} · ${s(p.path)}`;
    case "report_saved":
      return `서버가 최종 보고서 저장 · 인용 검증 ${s(p.validation)}`;
    case "decision_made":
      return `${p.revised ? "재확정(발송 메시지 법령 미확인) · " : ""}${s(p.decision)} · ${label(REASON_LABEL, s(p.reason_code))}`;
    case "server_nudge":
      return "확정 ACTION인데 검토 요청이 없어 서버가 1회 재요청";
    case "approval_required":
      return `${s((p.args as P | undefined)?.channel)} · ${s((p.args as P | undefined)?.subject)}`;
    case "approval_decided":
    case "approval_result":
      return s(p.status);
    case "run_resumed":
      return p.decision === "approve" ? "승인으로 재개" : "거절로 재개";
    case "run_completed":
      return `${s(p.decision)}`;
    case "run_failed":
      return s((p.error as P | undefined)?.message ?? (p.error as P | undefined)?.code ?? "");
    default:
      return "";
  }
}

const KIND: Record<string, string> = {
  decision_made: "key",
  approval_required: "warn",
  run_failed: "bad",
  tool_blocked: "bad",
  run_completed: "good",
  approval_result: "good",
};

export function Timeline({ events }: { events: RunEvent[] }) {
  if (!events.length) return <Empty>아직 기록된 실행 이벤트가 없습니다.</Empty>;
  return (
    <ol className="timeline" aria-label="실행 타임라인">
      {events.map((e) => (
        <li key={e.seq} className={`tl-item ${KIND[e.type] ?? ""}`} data-type={e.type}>
          <span className="tl-seq">#{e.seq}</span>
          <span className="tl-time">{new Date(e.created_at).toLocaleTimeString("ko-KR", { hour12: false })}</span>
          <span className="tl-type">{label(EVENT_LABEL, e.type)}</span>
          <span className="tl-desc">{describe(e)}</span>
        </li>
      ))}
    </ol>
  );
}
