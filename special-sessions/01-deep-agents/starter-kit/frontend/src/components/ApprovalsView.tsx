import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { fmtTime } from "../labels";
import type { Approval, OutboxItem } from "../types";
import { ApprovalLookup } from "./ApprovalDetailView";
import { ApprovalBadge, Empty, ErrorBox, Loading } from "./Badges";

/** 승인함 + Mock Outbox. Outbox는 승인 후 '발송된 것으로 기록'된 항목이며 실제 외부 전송은 없다. */
export function ApprovalsView({ user, refreshKey, onOpenRun, onOpenDetail }: {
  user: string; refreshKey: number; onOpenRun: (runId: string) => void; onOpenDetail?: (approvalId: string) => void;
}) {
  const [items, setItems] = useState<Approval[] | null>(null);
  const [outbox, setOutbox] = useState<OutboxItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let off = false;
    Promise.all([api.approvals(user), api.outbox(user)]).then(
      ([a, o]) => {
        if (off) return;
        setItems(a);
        setOutbox(o);
        setErr(null);
      },
      (e) => !off && setErr(errorText(e)),
    );
    return () => {
      off = true;
    };
  }, [user, refreshKey]);

  if (err) return <ErrorBox message={err} />;
  if (!items || !outbox) return <Loading />;
  return (
    <div className="grid-2">
      <section className="card" aria-label="승인함">
        <h3>승인 요청 ({items.filter((a) => a.status === "PENDING_APPROVAL").length}건 대기)</h3>
        {onOpenDetail && <ApprovalLookup user={user} onFound={onOpenDetail} />}
        {!items.length ? (
          <Empty>승인 요청이 없습니다.</Empty>
        ) : (
          <ul className="approvals">
            {items.map((a) => (
              <li key={a.approval_id}>
                <ApprovalBadge status={a.status} /> <strong>{a.action_args?.subject ?? a.action_name}</strong>
                <div className="muted small">
                  {a.request_ref ? `${a.request_ref} · ` : ""}{a.event_id} v{a.event_version} · {fmtTime(a.created_at)}
                  {a.expires_at ? ` · 만료 ${fmtTime(a.expires_at)}` : ""}
                  {a.notification_status ? ` · 알림 ${a.notification_status}` : ""}
                </div>
                {onOpenDetail && (
                  <button className="link" onClick={() => onOpenDetail(a.approval_id)}>
                    상세 검토
                  </button>
                )}{" "}
                {a.run_id && (
                  <button className="link" onClick={() => onOpenRun(a.run_id!)}>
                    실행 열기
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="card" aria-label="Mock Outbox">
        <h3>Mock Outbox ({outbox.length})</h3>
        <p className="muted small">실제 이메일·Slack으로 보내지 않고 로컬에만 기록합니다.</p>
        {!outbox.length ? (
          <Empty>발송 기록이 없습니다.</Empty>
        ) : (
          <ul className="outbox">
            {outbox.map((o) => (
              <li key={o.outbox_id}>
                <strong>{String((o.payload as { subject?: string }).subject ?? o.channel)}</strong>
                <div className="muted small">
                  {o.channel} · {fmtTime(o.created_at)}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
