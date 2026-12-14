import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { REASON_LABEL, fmtTime, label } from "../labels";
import type { RunDetail } from "../types";
import { useRunStream, type StreamState } from "../useRunStream";
import { ApprovalPanel } from "./ApprovalPanel";
import { ApprovalBadge, DecisionBadge, ErrorBox, Loading, ModeBadge, StatusBadge } from "./Badges";
import { EvidenceView } from "./EvidenceView";
import { FilesView } from "./FilesView";
import { PlanView } from "./PlanView";
import { ReportView } from "./ReportView";
import { SubagentView } from "./SubagentView";
import { Timeline } from "./Timeline";

const TABS = [
  ["timeline", "타임라인"],
  ["plan", "계획"],
  ["subagents", "Subagent"],
  ["evidence", "근거"],
  ["files", "파일"],
  ["report", "보고서"],
  ["approval", "승인"],
] as const;
type Tab = (typeof TABS)[number][0];

const LIVE = new Set(["QUEUED", "RUNNING"]);
const REFRESH_ON = new Set(["run_started", "decision_made", "approval_required", "run_completed", "run_failed", "approval_result",
  "file_created", "report_saved"]);

const STREAM_KO: Record<StreamState, string> = {
  idle: "",
  loading: "기록 불러오는 중",
  connecting: "실시간 연결 중",
  open: "실시간 수신 중",
  reconnecting: "연결이 끊겨 재연결 중",
  paused: "승인 대기로 일시 정지",
  ended: "실행 종료",
  error: "실시간 연결 실패",
};

type Phase = { model_calls?: number; tool_calls?: number; total_tokens?: number };

/**
 * 사용량 합계. initial·nudge·policy_reject는 같은 Budget을 공유하는 누적값이라 그중 최댓값만 쓰고,
 * resume은 별도 Budget이라 더한다(중복 합산 방지).
 */
export function usageTotal(usage: Record<string, unknown> | null) {
  if (!usage) return null;
  const pick = (k: string) => (usage[k] as Phase | undefined) ?? null;
  const first = ["initial", "nudge", "policy_reject"].map(pick).filter((p): p is Phase => !!p)
    .sort((a, b) => (b.model_calls ?? 0) - (a.model_calls ?? 0))[0];
  const resume = pick("resume");
  if (!first && !resume) return null;
  const sum = (k: keyof Phase) => (first?.[k] ?? 0) + (resume?.[k] ?? 0);
  return { model_calls: sum("model_calls"), tool_calls: sum("tool_calls"), total_tokens: sum("total_tokens") };
}

/** 실행 한 건의 화면 상태(실행 중/승인 대기/완료/SILENT/HOLD/거절/실패)를 한 문장으로 안내한다. */
export function stateMessage(run: RunDetail): { kind: string; text: string } {
  const a = run.approval?.status;
  if (run.status === "FAILED")
    return { kind: "bad", text: `실행이 실패했습니다: ${run.error?.message ?? run.error?.code ?? "알 수 없는 오류"}` };
  if (run.status === "QUEUED") return { kind: "info", text: "실행 대기 중입니다." };
  if (run.status === "RUNNING")
    return { kind: "info", text: a === "APPROVED" ? "승인되어 에이전트가 검토 요청을 실행하고 있습니다." : "에이전트가 이벤트를 분석하고 있습니다." };
  if (run.status === "WAITING_APPROVAL")
    return { kind: "warn", text: "조치가 필요하다고 판단했습니다. 승인 탭에서 검토 요청 발송을 승인하거나 거절하세요." };
  if (a === "REJECTED") return { kind: "muted", text: "담당자가 검토 요청을 거절했습니다. 아무것도 발송되지 않았습니다." };
  if (a === "EXECUTED") return { kind: "good", text: "승인 후 검토 요청을 Mock Outbox에 기록했습니다(실제 발송 없음)." };
  if (a === "SUPERSEDED") return { kind: "muted", text: "더 새로운 이벤트 버전(정정·해결 공지)이 도착해 이 승인 요청은 대체되었습니다. 발송하지 않았습니다." };
  if (a === "EXPIRED") return { kind: "muted", text: "승인 요청 유효시간이 지나 만료되었습니다. 발송하지 않았습니다. 필요하면 새 사례로 다시 분석하세요." };
  if (run.decision === "SILENT")
    return { kind: "muted", text: `알림이 필요하지 않다고 판단했습니다 — ${label(REASON_LABEL, run.reason_code)}.` };
  if (run.decision === "HOLD")
    return { kind: "warn", text: `근거나 정보가 부족해 판단을 보류했습니다 — ${label(REASON_LABEL, run.reason_code)}. 보고서에서 부족한 정보를 확인하세요.` };
  return { kind: "good", text: "실행이 완료되었습니다." };
}

const EVENT_FIELDS = [
  ["source", "출처"], ["published_at", "발행"], ["event_type", "유형"], ["industry", "업종"], ["work_type", "작업"],
  ["hazard_types", "위험 유형"], ["equipment", "설비"], ["status", "상태"], ["summary", "요약"], ["details", "상세"],
  ["reporter_note", "비고"],
] as const;

export function RunDetailView({ user, runId, onChanged }: { user: string; runId: string; onChanged: () => void }) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("timeline");
  const [refreshKey, setRefreshKey] = useState(0);
  const [streamNonce, setStreamNonce] = useState(0);

  const load = useCallback(() => {
    api.run(user, runId).then(
      (r) => {
        setRun(r);
        setErr(null);
      },
      (e) => setErr(errorText(e)),
    );
  }, [user, runId]);

  useEffect(() => {
    setRun(null);
    setTab("timeline");
    load();
  }, [load]);

  const refresh = useCallback(() => {
    load();
    setRefreshKey((k) => k + 1);
    onChanged();
  }, [load, onChanged]);

  // 실행 정보를 받기 전에는 live 여부를 모른다(null) → 구독을 미뤄 초기 이중 조회를 없앤다
  const live = run ? LIVE.has(run.status) : null;
  const { events, state, reconnects } = useRunStream(user, runId, live, refresh, streamNonce);
  // 승인·거절 후: 재개된 실행의 이벤트를 다시 받는다(동기 재개로 이미 끝났어도 REST로 따라잡음)
  const afterDecision = useCallback(() => {
    refresh();
    setStreamNonce((n) => n + 1);
  }, [refresh]);

  // 판단·파일·종료 이벤트가 오면 요약과 탭 내용을 다시 읽는다
  const last = events[events.length - 1];
  useEffect(() => {
    if (last && REFRESH_ON.has(last.type)) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [last?.seq]);

  // 승인 대기로 바뀌면 승인 탭을 연다
  useEffect(() => {
    if (run?.status === "WAITING_APPROVAL") setTab("approval");
  }, [run?.status]);

  if (err) return <ErrorBox message={err} />;
  if (!run) return <Loading what="실행 정보 불러오는 중" />;
  const msg = stateMessage(run);
  const title = (run.event?.title as string | undefined) ?? run.event_id;
  const total = usageTotal(run.usage);
  const mode = run.usage?.agent_mode as string | undefined;
  // WAI-ARIA 탭 패턴: 좌우 화살표·Home·End로 탭 이동(roving tabindex)
  const tabKeys = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    const i = TABS.findIndex(([k]) => k === tab);
    const n = TABS.length;
    const next = { ArrowRight: (i + 1) % n, ArrowLeft: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    setTab(TABS[next][0]);
    document.getElementById(`tab-${TABS[next][0]}`)?.focus();
  };
  const ev = run.event ?? {};

  return (
    <div className="run-detail" data-run-id={run.run_id} data-status={run.status}>
      <section className="card summary">
        <h2>{title}</h2>
        <p className="row wrap">
          <StatusBadge status={run.status} /> <DecisionBadge decision={run.decision} />{" "}
          <ApprovalBadge status={run.approval?.status} hidePending={run.status === "WAITING_APPROVAL"} />
          <ModeBadge mode={mode} />
          <span className="muted small">
            {run.event_id} v{run.event_version} · {run.path === "deterministic" ? "결정론적 사전 판정" : "에이전트 실행"} · 시작{" "}
            {fmtTime(run.created_at)}
          </span>
        </p>
        <p className={`state-msg ${msg.kind}`} data-testid="state-message">
          {msg.text}
        </p>
        {run.decision_json?.reason_summary && <p className="small">판단 요약: {run.decision_json.reason_summary}</p>}
        {run.reason_code && <p className="small muted">사유 코드: {run.reason_code} ({label(REASON_LABEL, run.reason_code)})</p>}
        {total ? (
          <p className="small muted" data-testid="usage">
            모델 호출 {total.model_calls}회 · 도구 호출 {total.tool_calls}회 ·{" "}
            {mode === "fixture"
              ? `합성 토큰 ${total.total_tokens.toLocaleString()}(문자 수 기반, 실제 사용량 아님)`
              : `토큰 ${total.total_tokens.toLocaleString()}`}
          </p>
        ) : (
          run.path === "deterministic" && <p className="small muted" data-testid="usage">모델 호출 0회(결정론적 판정)</p>
        )}
        <p className="small muted" aria-live="polite">
          {run.status === "WAITING_APPROVAL" ? STREAM_KO.paused : live || state !== "ended" ? STREAM_KO[state] : "실행 종료(기록 표시)"}
          {reconnects > 0 ? ` · 재연결 ${reconnects}회` : ""}
          {state === "error" && (
            <>
              {" "}
              <button type="button" className="link" onClick={() => setStreamNonce((n) => n + 1)}>
                다시 시도
              </button>
            </>
          )}
        </p>
      </section>

      {run.event && (
        <details className="card event-original" data-testid="event-original">
          <summary>이벤트 원문 보기 {ev.synthetic ? "(교육용 합성 데이터)" : ""}</summary>
          <dl className="small">
            {EVENT_FIELDS.filter(([k]) => ev[k] !== undefined && ev[k] !== null && ev[k] !== "").map(([k, t]) => (
              <div key={k} className="row">
                <dt>{t}</dt>
                <dd>{Array.isArray(ev[k]) ? (ev[k] as unknown[]).join(", ") : String(ev[k])}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}

      <nav className="tabs" role="tablist" aria-label="실행 상세">
        {TABS.map(([k, t]) => (
          <button key={k} id={`tab-${k}`} role="tab" aria-selected={tab === k} aria-controls="run-tabpanel"
                  tabIndex={tab === k ? 0 : -1} onKeyDown={tabKeys}
                  className={tab === k ? "tab active" : "tab"} onClick={() => setTab(k)}>
            {t}
            {k === "approval" && run.status === "WAITING_APPROVAL" ? " ●" : ""}
          </button>
        ))}
      </nav>

      <div className="tab-body" role="tabpanel" id="run-tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "timeline" && <Timeline events={events} />}
        {tab === "plan" && <PlanView events={events} finalTodos={run.todos} path={run.path} />}
        {tab === "subagents" && <SubagentView events={events} />}
        {tab === "evidence" && <EvidenceView user={user} runId={runId} refreshKey={refreshKey} />}
        {tab === "files" && <FilesView user={user} runId={runId} refreshKey={refreshKey} />}
        {tab === "report" && <ReportView user={user} runId={runId} refreshKey={refreshKey} decision={run.decision} hasReport={run.has_report} />}
        {tab === "approval" && <ApprovalPanel user={user} approval={run.approval} onDecided={afterDecision} />}
      </div>
    </div>
  );
}
