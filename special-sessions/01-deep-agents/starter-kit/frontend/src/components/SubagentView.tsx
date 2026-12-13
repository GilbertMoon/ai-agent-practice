import { SUBAGENT_LABEL, label } from "../labels";
import type { RunEvent } from "../types";
import { Empty } from "./Badges";

interface Row {
  name: string;
  description: string;
  status: "running" | "done" | "error";
  ms?: number;
  preview?: string;
  tools: string[];
}

/** subagent_started/completed 쌍과, 그 사이에 해당 subagent가 호출한 도구를 묶어서 보여 준다. */
export function buildRows(events: RunEvent[]): Row[] {
  const rows: Row[] = [];
  for (const e of events) {
    const p = e.payload as Record<string, unknown>;
    if (e.type === "subagent_started") {
      rows.push({ name: String(p.subagent), description: String(p.description ?? ""), status: "running", tools: [] });
    } else if (e.type === "subagent_completed") {
      const r = [...rows].reverse().find((x) => x.name === p.subagent && x.status === "running");
      if (r) {
        r.status = p.status === "error" ? "error" : "done";
        r.ms = Number(p.ms);
        r.preview = String(p.result_preview ?? "");
      }
    } else if (e.type === "tool_started" && p.agent !== "coordinator") {
      const r = [...rows].reverse().find((x) => x.status === "running" && x.name === p.agent);
      r?.tools.push(String(p.tool));
    }
  }
  return rows;
}

export function SubagentView({ events }: { events: RunEvent[] }) {
  const rows = buildRows(events);
  if (!rows.length) return <Empty>위임된 Subagent가 없습니다.</Empty>;
  return (
    <div className="cards">
      {rows.map((r, i) => (
        <section key={i} className={`card subagent sa-${r.status}`} aria-label={r.name}>
          <h4>
            {label(SUBAGENT_LABEL, r.name)}{" "}
            <span className="badge">{r.status === "running" ? "실행 중" : r.status === "error" ? "오류" : "완료"}</span>
          </h4>
          {r.description && <p className="muted small">지시: {r.description}</p>}
          {r.tools.length > 0 && <p className="small">도구: {r.tools.join(" → ")}</p>}
          {r.ms !== undefined && <p className="small">소요: {(r.ms / 1000).toFixed(1)}초</p>}
          {r.preview && <pre className="preview">{r.preview}</pre>}
        </section>
      ))}
    </div>
  );
}
