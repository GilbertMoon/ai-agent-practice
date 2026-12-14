import { useCallback, useEffect, useState } from "react";
import { api, ApiError, errorText } from "../api";
import { fmtTime, label, REASON_LABEL } from "../labels";
import type { ApprovalDetail } from "../types";
import { ApprovalBadge, Empty, ErrorBox, Loading } from "./Badges";
import { Markdown } from "./Markdown";

const NOTIFY_LABEL: Record<string, string> = {
  PREVIEW: "미리보기만 생성(외부 발송 없음)",
  SENT: "Slack 채널 게시 요청 성공(개인 기기 수신은 별도 확인)",
  FAILED: "알림 실패 — 이 화면에서 그대로 처리할 수 있습니다",
  UNKNOWN: "전송 결과 불명 — 채널을 확인한 뒤 다시 보내기",
  PENDING: "알림 준비 중",
  SKIPPED: "알림 끔",
};

/**
 * 승인 상세(/approvals/{요청 ID}). Slack 알림 링크·요청 번호 조회로 연다.
 * - 열기·새로고침·미리보기는 GET만 부른다 → 상태가 바뀌지 않는다.
 * - 본인 요청만 보인다. 없는 요청·타인 요청은 '찾을 수 없음'이며 다른(최근) 요청으로 바꿔 보여 주지 않는다.
 * - 승인·거절은 아래 버튼의 명시적 POST로만 한다. 서버가 소유자·대기 상태·만료·최신 정정을 다시 확인한다.
 */
export function ApprovalDetailView({ user, approvalId, onOpenRun, onClose }: {
  user: string; approvalId: string; onOpenRun: (runId: string) => void; onClose: () => void;
}) {
  const [d, setD] = useState<ApprovalDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [comment, setComment] = useState("");
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const load = useCallback(() => {
    api.approval(user, approvalId).then(
      (r) => {
        setD(r);
        setErr(null);
        setNotFound(false);
      },
      (e) => {
        if (e instanceof ApiError && e.status === 404) setNotFound(true);
        else setErr(errorText(e));
      },
    );
  }, [user, approvalId]);

  useEffect(load, [load]);

  if (notFound)
    return (
      <Empty>
        <h2>승인 요청을 찾을 수 없습니다</h2>
        <p>이 링크는 링크를 받은 본인 계정·본인 PC에서만 열립니다. 오른쪽 위 프로필이 본인 계정인지 확인하세요.</p>
        <p className="muted small">다른 사람의 요청이나 없는 요청은 보여 주지 않으며, 다른 요청으로 자동 이동하지 않습니다.</p>
        <button className="link" onClick={onClose}>승인함으로</button>
      </Empty>
    );
  if (err) return <ErrorBox message={err} />;
  if (!d) return <Loading />;

  const a = d.approval;
  const pending = a.status === "PENDING_APPROVAL";
  const canDecide = pending && d.validity.ok;
  const decide = async (approve: boolean) => {
    setBusy(true);
    setActionErr(null);
    try {
      await (approve ? api.approve : api.reject)(user, a.approval_id, comment.trim() || undefined, pin || undefined);
    } catch (e) {
      setActionErr(errorText(e));
    } finally {
      setBusy(false);
      load(); // 결정 결과(또는 다른 창에서 먼저 결정된 상태)를 다시 읽는다
    }
  };

  return (
    <section className="card approval-detail" aria-label="승인 상세" data-testid="approval-detail">
      <p className="muted small">
        <button className="link" onClick={onClose}>← 승인함</button>
      </p>
      <h2>
        승인 요청 {a.request_ref} <ApprovalBadge status={a.status} />
      </h2>
      <dl className="kv">
        <dt>담당자 계정</dt>
        <dd>{user}</dd>
        <dt>사건</dt>
        <dd>
          {d.event.title ?? "—"} <span className="muted small">({d.event.event_id} v{d.event.version}
          {d.latest_event_version && d.latest_event_version !== d.event.version ? ` · 최신 수신 v${d.latest_event_version}` : ""})</span>
        </dd>
        <dt>위험 유형</dt>
        <dd>{(d.event.hazard_types ?? []).join(", ") || "—"}</dd>
        <dt>판단</dt>
        <dd>
          {d.run?.decision ?? "—"} · {label(REASON_LABEL, d.run?.reason_code ?? null)}
          {d.run?.decision_json?.reason_summary && <div className="muted small">{d.run.decision_json.reason_summary}</div>}
        </dd>
        <dt>예정된 동작</dt>
        <dd>
          {a.action_name} → {a.action_args?.channel ?? "—"} <span className="muted small">(승인 후 Mock Outbox 기록, 실제 발송 아님)</span>
          <div><strong>{a.action_args?.subject ?? ""}</strong></div>
          <pre className="preview">{a.action_args?.message ?? ""}</pre>
        </dd>
        <dt>요청·만료</dt>
        <dd data-testid="approval-expiry">
          요청 {fmtTime(a.created_at)} · 만료 {a.expires_at ? fmtTime(a.expires_at) : "—"}
        </dd>
        <dt>현재 확인</dt>
        <dd data-testid="approval-validity" className={d.validity.ok ? "" : "warn"}>
          {d.validity.message}
        </dd>
        <dt>승인 대기 알림</dt>
        <dd data-testid="approval-notification">
          {d.notification ? `${NOTIFY_LABEL[d.notification.status] ?? d.notification.status} (${d.notification.mode})` : "알림 기록 없음"}
        </dd>
        {a.comment && (
          <>
            <dt>처리 기록</dt>
            <dd>{a.comment}</dd>
          </>
        )}
      </dl>

      {canDecide ? (
        <div className="approval-actions">
          <label className="small" htmlFor="detail-comment">검토 의견(선택, 500자 이내)</label>
          <textarea id="detail-comment" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} />
          {d.approver_pin_required && (
            <>
              <label className="small" htmlFor="detail-pin">승인 확인 PIN(본인 PC의 .env에 설정한 값)</label>
              <input id="detail-pin" type="password" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} />
            </>
          )}
          <div className="row">
            <button disabled={busy} onClick={() => decide(true)}>승인하고 발송(Mock)</button>
            <button disabled={busy} className="danger" onClick={() => decide(false)}>거절</button>
          </div>
        </div>
      ) : (
        <p className="muted small" data-testid="approval-closed">
          {pending ? "지금은 승인할 수 없습니다(위 '현재 확인' 참고)." : "이미 처리된 요청입니다. 같은 요청은 다시 승인·거절할 수 없습니다."}
        </p>
      )}
      <ErrorBox message={actionErr} />
      {d.run && (
        <p>
          <button className="link" onClick={() => onOpenRun(d.run!.run_id)}>실행 타임라인·근거 열기</button>
        </p>
      )}
      <h3>보고서</h3>
      {d.report ? <Markdown text={d.report.markdown} /> : <Empty>보고서가 없습니다.</Empty>}
    </section>
  );
}

/** 알림 링크가 막혔을 때: 요청 번호(R-XXXXXX)로 본인 승인 요청을 찾는다. */
export function ApprovalLookup({ user, onFound }: { user: string; onFound: (approvalId: string) => void }) {
  const [ref, setRef] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const find = () => {
    setErr(null);
    api.lookupApproval(user, ref).then((r) => onFound(r.approval_id), (e) => setErr(errorText(e)));
  };
  return (
    <div className="row" aria-label="요청 번호로 찾기">
      <input aria-label="요청 번호" placeholder="R-1A2B3C" value={ref} onChange={(e) => setRef(e.target.value)} />
      <button onClick={find} disabled={!ref.trim()}>요청 번호로 열기</button>
      <ErrorBox message={err} />
    </div>
  );
}
