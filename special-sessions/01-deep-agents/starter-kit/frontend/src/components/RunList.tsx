import { fmtTime } from "../labels";
import type { RunSummary } from "../types";
import { ApprovalBadge, DecisionBadge, Empty, ModeBadge, StatusBadge } from "./Badges";

export function RunList({ runs, selected, onSelect }: {
  runs: RunSummary[]; selected: string | null; onSelect: (id: string) => void;
}) {
  if (!runs.length) return <Empty>아직 처리한 이벤트가 없습니다. 이벤트 수신함에서 예제 이벤트를 수신해 보세요.</Empty>;
  return (
    <ul className="run-list" aria-label="처리 이력">
      {runs.map((r) => (
        <li key={r.run_id}>
          <button
            className={`run-item ${selected === r.run_id ? "active" : ""}`}
            aria-current={selected === r.run_id ? "true" : undefined}
            onClick={() => onSelect(r.run_id)}
            data-run-id={r.run_id}
          >
            <span className="run-title">{r.title ?? r.event_id}</span>
            <span className="row wrap small">
              <StatusBadge status={r.status} />
              <DecisionBadge decision={r.decision} />
              <ApprovalBadge status={r.approval_status} hidePending={r.status === "WAITING_APPROVAL"} />
              <ModeBadge mode={r.agent_mode} />
            </span>
            <span className="muted small">
              {r.event_id} v{r.event_version} · {fmtTime(r.created_at)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
