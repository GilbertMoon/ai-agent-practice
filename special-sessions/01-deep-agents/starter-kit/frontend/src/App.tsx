import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, errorText } from "./api";
import { ApprovalDetailView } from "./components/ApprovalDetailView";
import { ApprovalsView } from "./components/ApprovalsView";
import { Empty, ErrorBox, Loading } from "./components/Badges";
import { EventInbox } from "./components/EventInbox";
import { ProfileView } from "./components/ProfileView";
import { RunDetailView } from "./components/RunDetailView";
import { RunList } from "./components/RunList";
import type { Profile, Ready, RunSummary, SubmitResult } from "./types";

type View = "dashboard" | "profile" | "approvals";
const USER_KEY = "safetymate.user";
const DETAIL_PATH = /^\/approvals\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\/?$/i;

/** 주소창 /approvals/{요청 ID}(알림 링크)에서 요청 ID를 읽는다. 형식이 틀리면 null(다른 요청으로 바꾸지 않는다). */
export function approvalIdFromPath(pathname: string): string | null {
  const m = DETAIL_PATH.exec(pathname);
  return m ? m[1].toLowerCase() : null;
}

export default function App() {
  const [profiles, setProfiles] = useState<Profile[] | null>(null);
  const [ready, setReady] = useState<Ready | null>(null);
  const [bootErr, setBootErr] = useState<string | null>(null);
  const [user, setUser] = useState<string | null>(() => localStorage.getItem(USER_KEY));
  const [detailId, setDetailId] = useState<string | null>(() => approvalIdFromPath(window.location.pathname));
  const [view, setView] = useState<View>(() => (approvalIdFromPath(window.location.pathname) ? "approvals" : "dashboard"));
  const openDetail = useCallback((id: string | null) => {
    setDetailId(id);
    window.history.pushState(null, "", id ? `/approvals/${id}` : "/");
  }, []);
  useEffect(() => {
    const onPop = () => setDetailId(approvalIdFromPath(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [runsErr, setRunsErr] = useState<string | null>(null);
  // 선택한 실행은 '그 실행을 고른 사용자'와 함께 저장한다. 프로필을 바꾼 첫 렌더에서
  // 이전 사용자의 실행을 새 사용자로 조회(→ 404)하지 않도록 선택을 사용자에 묶는다.
  const [selection, setSelection] = useState<{ user: string; runId: string } | null>(null);
  const selected = selection && selection.user === user ? selection.runId : null;
  const setSelected = useCallback((runId: string | null) => {
    setSelection(runId && user ? { user, runId } : null);
  }, [user]);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    Promise.all([api.profiles(), api.ready()]).then(
      ([p, r]) => {
        setProfiles(p);
        setReady(r);
      },
      (e) => setBootErr(errorText(e)),
    );
  }, []);

  // 저장된 사용자가 더 이상 없으면 선택 해제
  useEffect(() => {
    if (profiles && user && !profiles.some((p) => p.user_id === user)) setUser(null);
  }, [profiles, user]);

  // 프로필을 바꾼 뒤 늦게 도착한 이전 사용자의 응답은 버린다.
  const userRef = useRef(user);
  userRef.current = user;
  const loadRuns = useCallback(() => {
    if (!user) return;
    api.runs(user).then(
      (r) => {
        if (userRef.current !== user) return;
        setRuns(r);
        setRunsErr(null);
      },
      (e) => userRef.current === user && setRunsErr(errorText(e)),
    );
  }, [user]);

  useEffect(() => {
    setRuns(null);
    setRunsErr(null);
    if (user) localStorage.setItem(USER_KEY, user);
    loadRuns();
  }, [user, loadRuns]);

  // 진행 중인 실행이 있으면 목록 상태를 주기적으로 갱신(상세 화면은 SSE로 갱신)
  const busy = useMemo(() => runs?.some((r) => r.status === "QUEUED" || r.status === "RUNNING") ?? false, [runs]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(loadRuns, 3000);
    return () => clearInterval(t);
  }, [busy, loadRuns]);

  const changed = useCallback(() => {
    loadRuns();
    setTick((t) => t + 1);
  }, [loadRuns]);

  const submitted = (r: SubmitResult) => {
    setSelected(r.run_id);
    changed();
  };

  const counts = useMemo(() => {
    const c = { total: 0, action: 0, silent: 0, hold: 0, waiting: 0, failed: 0 };
    for (const r of runs ?? []) {
      c.total++;
      if (r.decision === "ACTION") c.action++;
      if (r.decision === "SILENT") c.silent++;
      if (r.decision === "HOLD") c.hold++;
      if (r.status === "WAITING_APPROVAL") c.waiting++;
      if (r.status === "FAILED") c.failed++;
    }
    return c;
  }, [runs]);

  const current = profiles?.find((p) => p.user_id === user);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden>
            ⛑
          </span>
          <div>
            <h1>SafetyMate</h1>
            <p className="muted small">산업안전 개인 AI 에이전트 · SS01 Deep Agents 레퍼런스</p>
          </div>
        </div>
        <nav className="nav" aria-label="화면">
          {(
            [
              ["dashboard", "대시보드"],
              ["profile", "프로필"],
              ["approvals", `승인함${counts.waiting ? ` (${counts.waiting})` : ""}`],
            ] as const
          ).map(([k, t]) => (
            <button key={k} className={view === k ? "nav-btn active" : "nav-btn"}
                    onClick={() => { if (detailId) openDetail(null); setView(k); }} disabled={!user}
                    aria-current={view === k ? "page" : undefined}>
              {t}
            </button>
          ))}
        </nav>
        <div className="user-select">
          <label htmlFor="profile-select" className="small">
            사용자 프로필
          </label>
          <select id="profile-select" value={user ?? ""} onChange={(e) => setUser(e.target.value || null)}>
            <option value="">— 선택 —</option>
            {profiles?.map((p) => (
              <option key={p.user_id} value={p.user_id}>
                {p.display_name}
              </option>
            ))}
          </select>
        </div>
      </header>

      {ready && (
        <div className={`readybar ${ready.status === "ready" ? "ok" : "bad"}`} data-testid="readybar">
          {ready.agent_mode === "fixture" && (
            <strong className="fixture-flag">오프라인 데모 모드: 스크립트 모델·키워드 검색(실제 LLM 판단 아님) · </strong>
          )}
          DB {ready.status === "ready" ? "준비됨" : "준비 안 됨"} · 청크 {String(ready.database?.chunks ?? "?")}개 · LLM{" "}
          {ready.agent_mode === "fixture" ? "사용 안 함" : ready.llm_configured ? `설정됨(${ready.chat_model})` : "미설정"} · LangSmith{" "}
          {ready.langsmith_tracing ? `추적 중(${ready.langsmith_project})` : "꺼짐"}
        </div>
      )}
      <ErrorBox message={bootErr} />

      <main>
        {!profiles && !bootErr && <Loading what="초기화 중" />}
        {profiles && !user && (
          <Empty>
            <h2>사용자 프로필을 선택하세요</h2>
            <p>오른쪽 위에서 합성 사용자 프로필을 고르면, 그 사람에게 도착한 산업안전 이벤트를 에이전트가 처리하는 과정을 볼 수 있습니다.</p>
            <p className="muted small">교육용 로컬 앱입니다. 프로필 선택은 인증이 아닙니다.</p>
            {detailId && <p className="small">알림 링크로 들어왔습니다. 본인 프로필을 고르면 그 계정의 요청인지 확인한 뒤 열립니다.</p>}
          </Empty>
        )}

        {user && view === "approvals" && detailId && (
          <ApprovalDetailView
            key={`${user}:${detailId}`}
            user={user}
            approvalId={detailId}
            onClose={() => openDetail(null)}
            onOpenRun={(id) => {
              openDetail(null);
              setSelected(id);
              setView("dashboard");
            }}
          />
        )}

        {user && view === "profile" && <ProfileView key={user} user={user} />}
        {user && view === "approvals" && !detailId && (
          <ApprovalsView
            key={user}
            user={user}
            refreshKey={tick}
            onOpenDetail={(id) => openDetail(id)}
            onOpenRun={(id) => {
              setSelected(id);
              setView("dashboard");
            }}
          />
        )}
        {user && view === "dashboard" && (
          <>
            <section className="stats" aria-label="요약">
              <div className="stat">
                <b>{counts.total}</b>처리한 이벤트
              </div>
              <div className="stat action">
                <b>{counts.action}</b>조치 필요
              </div>
              <div className="stat warn">
                <b>{counts.waiting}</b>승인 대기
              </div>
              <div className="stat">
                <b>{counts.silent}</b>알림 없음
              </div>
              <div className="stat">
                <b>{counts.hold}</b>보류
              </div>
              <div className="stat bad">
                <b>{counts.failed}</b>실패
              </div>
            </section>
            <div className="layout">
              <aside className="sidebar">
                <h3>{current?.display_name} — 이벤트 수신함</h3>
                <EventInbox key={user} user={user} onSubmitted={submitted} />
                <h3>처리 이력</h3>
                <ErrorBox message={runsErr} />
                {runs ? <RunList runs={runs} selected={selected} onSelect={setSelected} /> : <Loading />}
              </aside>
              <section className="detail">
                {selected ? (
                  <RunDetailView key={selected} user={user} runId={selected} onChanged={changed} />
                ) : (
                  <Empty>왼쪽에서 이벤트를 수신하거나 처리 이력을 선택하세요.</Empty>
                )}
              </section>
            </div>
          </>
        )}
      </main>
      <footer className="footer muted small">
        모든 이벤트·프로필은 합성 데이터입니다. 보고서는 참고용이며 법적 판단이나 현장 안전관리자의 판단을 대체하지 않습니다. 외부 발송은 Mock입니다.
      </footer>
    </div>
  );
}
