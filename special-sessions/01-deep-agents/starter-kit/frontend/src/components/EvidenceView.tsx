import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import type { EvidenceRow } from "../types";
import { Empty, ErrorBox, Loading } from "./Badges";
import { safeUrl } from "./Markdown";

/** 검색된 근거(문서 발췌). 판단에 인용된 근거는 '인용' 배지로 구분한다. 발췌는 비신뢰 텍스트 → 일반 텍스트로만 렌더링. */
export function EvidenceView({ user, runId, refreshKey }: { user: string; runId: string; refreshKey: number }) {
  const [rows, setRows] = useState<EvidenceRow[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [onlyCited, setOnlyCited] = useState(false);

  useEffect(() => {
    let off = false;
    api.evidence(user, runId).then((r) => !off && setRows(r), (e) => !off && setErr(errorText(e)));
    return () => {
      off = true;
    };
  }, [user, runId, refreshKey]);

  if (err) return <ErrorBox message={err} />;
  if (!rows) return <Loading />;
  if (!rows.length) return <Empty>검색된 근거가 없습니다. (결정론적 판정이거나 관련도 하한을 넘는 문서가 없음)</Empty>;
  const shown = onlyCited ? rows.filter((r) => r.cited) : rows;
  return (
    <div>
      <label className="small">
        <input type="checkbox" checked={onlyCited} onChange={(e) => setOnlyCited(e.target.checked)} /> 인용된 근거만 보기 (
        {rows.filter((r) => r.cited).length}/{rows.length})
      </label>
      <div className="cards">
        {shown.map((r) => (
          <article key={r.chunk_id} className={`card evidence ${r.cited ? "cited" : ""}`} id={`ev-${r.chunk_id}`}>
            <header>
              <code>{r.chunk_id}</code> {r.cited ? <span className="badge cited">인용</span> : <span className="badge">참고</span>}
              <span className="muted small"> 점수 {r.score.toFixed(3)} · 순위 {r.rank}</span>
            </header>
            <p className="small">
              <strong>{r.title}</strong> ({r.document_id} p.{r.page}){r.publisher ? ` · ${r.publisher}` : ""}
              {r.category ? ` · ${r.category}` : ""}
            </p>
            <p className="excerpt">{r.text.length > 600 ? r.text.slice(0, 600) + "…" : r.text}</p>
            <p className="muted small">
              검색어: {r.query}
              {r.source_url && safeUrl(r.source_url) && (
                <>
                  {" · "}
                  <a href={safeUrl(r.source_url)} target="_blank" rel="noopener noreferrer">
                    원문
                  </a>
                </>
              )}
            </p>
          </article>
        ))}
      </div>
    </div>
  );
}
