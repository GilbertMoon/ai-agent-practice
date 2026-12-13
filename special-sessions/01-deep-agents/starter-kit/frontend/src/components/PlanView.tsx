import type { RunEvent, Todo } from "../types";
import { Empty } from "./Badges";

const MARK: Record<string, string> = { completed: "✔", in_progress: "▶", pending: "○" };
const STATUS_KO: Record<string, string> = { completed: "완료", in_progress: "진행 중", pending: "대기" };

/** 최신 plan_updated 이벤트(실시간) 또는 실행 종료 후 저장된 todos를 보여 준다. */
export function PlanView({ events, finalTodos, path }: { events: RunEvent[]; finalTodos: Todo[] | null; path: string }) {
  const updates = events.filter((e) => e.type === "plan_updated");
  const latest = updates.length ? ((updates[updates.length - 1].payload.todos as Todo[]) ?? []) : null;
  const todos = latest ?? finalTodos ?? [];
  if (path === "deterministic")
    return <Empty>결정론적 사전 판정으로 끝난 실행이라 에이전트 계획이 없습니다(모델 호출 0회).</Empty>;
  if (!todos.length) return <Empty>아직 계획이 작성되지 않았습니다.</Empty>;
  const done = todos.filter((t) => t.status === "completed").length;
  return (
    <div>
      <p className="muted">
        진행 {done}/{todos.length} · 계획 갱신 {updates.length}회
      </p>
      <ul className="todos" aria-label="에이전트 계획">
        {todos.map((t, i) => (
          <li key={i} className={`todo todo-${t.status}`}>
            <span className="todo-mark" aria-hidden>
              {MARK[t.status] ?? "○"}
            </span>
            <span className="todo-text">{t.content}</span>
            <span className="todo-status">{STATUS_KO[t.status] ?? t.status}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
