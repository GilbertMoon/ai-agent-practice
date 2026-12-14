import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { REASON_LABEL, label } from "../labels";
import type { CatalogItem, SubmitResult } from "../types";
import { Empty, ErrorBox, Loading } from "./Badges";

/** 이벤트 수신함: 예제(합성) 이벤트를 선택한 사용자에게 도착한 것으로 재생한다. */
export function EventInbox({ user, onSubmitted }: { user: string; onSubmitted: (r: SubmitResult) => void }) {
  const [items, setItems] = useState<CatalogItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [last, setLast] = useState<{ file: string; r: SubmitResult } | null>(null);

  useEffect(() => {
    api.catalog().then(setItems, (e) => setErr(errorText(e)));
  }, []);

  const replay = async (file: string) => {
    setBusy(file);
    setErr(null);
    try {
      const r = await api.replay(user, file);
      setLast({ file, r });
      onSubmitted(r);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  if (!items) return err ? <ErrorBox message={err} /> : <Loading />;
  if (!items.length) return <Empty>예제 이벤트가 없습니다.</Empty>;
  return (
    <section aria-label="이벤트 수신함">
      <p className="muted small">모든 이벤트는 교육용 합성 데이터입니다(실제 사고 아님).</p>
      <ul className="inbox">
        {items.map((it) => (
          <li key={it.file} className="inbox-item">
            <div>
              <strong>{it.title}</strong>
              <div className="muted small">
                {it.event_id} v{it.version} · {it.event_type}
                {it.industry ? ` · ${it.industry}` : ""}
                {it.status ? ` · ${it.status}` : ""}
              </div>
            </div>
            <button
              className="secondary"
              disabled={busy !== null}
              onClick={() => replay(it.file)}
              aria-label={`${it.file} 수신`}
              data-file={it.file}
            >
              {busy === it.file ? "처리 중…" : "수신"}
            </button>
          </li>
        ))}
      </ul>
      {last && (
        <p className="notice small" role="status">
          {last.file}:{" "}
          {last.r.path === "existing"
            ? (last.r.message ?? "이미 처리한 같은 버전입니다(기존 실행을 표시).")
            : last.r.path === "deterministic"
              ? `사전 판정으로 종료 — ${label(REASON_LABEL, last.r.reason_code)} (모델 호출 없음)`
              : "에이전트 실행을 시작했습니다."}
        </p>
      )}
      <ErrorBox message={err} />
    </section>
  );
}
