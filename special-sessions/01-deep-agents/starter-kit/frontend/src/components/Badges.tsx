import { APPROVAL_LABEL, DECISION_LABEL, STATUS_LABEL, label } from "../labels";

export function StatusBadge({ status }: { status: string | null | undefined }) {
  return <span className={`badge status-${(status ?? "none").toLowerCase()}`}>{label(STATUS_LABEL, status)}</span>;
}

export function DecisionBadge({ decision }: { decision: string | null | undefined }) {
  if (!decision) return <span className="badge decision-none">판단 전</span>;
  return <span className={`badge decision-${decision.toLowerCase()}`}>{label(DECISION_LABEL, decision)}</span>;
}

/** 승인 상태 배지. 실행 상태가 이미 '승인 대기'이면 같은 말을 반복하지 않도록 hidePending으로 숨긴다. */
export function ApprovalBadge({ status, hidePending = false }: { status: string | null | undefined; hidePending?: boolean }) {
  if (!status || (hidePending && status === "PENDING_APPROVAL")) return null;
  return <span className={`badge approval-${status.toLowerCase()}`}>{label(APPROVAL_LABEL, status)}</span>;
}

/** 실행 모드 배지. fixture는 미리 짠 스크립트 실행이라 실제 판단이 아님을 항상 표시한다. 결정론적 판정(모드 없음)은 표시하지 않는다. */
export function ModeBadge({ mode }: { mode: string | null | undefined }) {
  if (mode === "fixture")
    return (
      <span className="badge mode-fixture" data-testid="mode-badge" title="오프라인 Fixture 모드: 스크립트 모델·키워드 검색으로 실행되어 실제 LLM 판단이 아닙니다">
        오프라인 Fixture
      </span>
    );
  if (mode === "live") return <span className="badge mode-live" data-testid="mode-badge">Live LLM</span>;
  return null;
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="error" role="alert">
      {message}
    </div>
  );
}

export function Loading({ what = "불러오는 중" }: { what?: string }) {
  return (
    <div className="loading" role="status">
      <span className="spinner" aria-hidden /> {what}…
    </div>
  );
}
