import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';

// POST /api/query 호출. 요청 JSON(본문)에는 질문과 모드만, 인증 토큰은 HTTP Header(Authorization)에만 넣는다.
// 결과를 network(응답 없음) / body-read(헤더는 받았으나 본문 수신 실패) / json / non-json 중 하나로 정리한다.
async function callQuery(question, live, token, fixture = false) {
  let response;
  try {
    response = await fetch('/api/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(live ? { Authorization: 'Bearer ' + token } : {}) },
      body: JSON.stringify({ question, live, fixture }),
    });
  } catch {
    return { kind: 'network', status: null, body: null };
  }
  let text;
  try {
    text = await response.text();
  } catch {
    // HTTP 상태는 받았지만 응답 본문 스트림이 중간에 끊긴 경우: 일부만 받은 본문은 해석하지 않는다.
    return { kind: 'body-read', status: response.status, ok: false,
             traceId: response.headers.get('X-Trace-Id'), body: null };
  }
  let body = null;
  try {
    body = JSON.parse(text);
  } catch {
    body = null;
  }
  return {
    kind: body !== null && typeof body === 'object' ? 'json' : 'non-json',
    status: response.status,
    ok: response.ok,
    traceId: response.headers.get('X-Trace-Id'),
    body,
  };
}

function statusLine(result) {
  if (result.kind === 'network') return '네트워크 오류 — 서버에 연결하지 못했습니다 (HTTP 응답 없음)';
  if (result.kind === 'body-read') return `HTTP ${result.status} · 전송 오류 — 응답 본문을 끝까지 받지 못했습니다 (다시 시도하세요)`;
  const label = result.ok ? '성공' : '오류';
  const suffix = result.kind === 'non-json' ? ' · JSON이 아닌 응답 (프록시/플랫폼 오류 가능)' : '';
  return `HTTP ${result.status} · ${label}${suffix}`;
}

// 답변과 근거 표시. sources는 검색 후보 전체이고, cited=true인 항목이 답변에 실제 인용된 근거다.
function AnswerView({ body }) {
  if (!body || body.answer === undefined) {
    return body?.detail ? <p id="error-detail" role="alert">{JSON.stringify(body.detail)}</p> : null;
  }
  return (
    <div>
      <p id="answer-meta" data-mode={body.mode} data-abstained={String(body.abstained)} data-chain={body.chain}>
        모드 {body.mode} · 라우트 {body.route} · 체인 {body.chain} · {body.abstained ? '답변 보류' : '답변'}
      </p>
      <p id="answer" style={{ whiteSpace: 'pre-wrap', padding: '0.75rem', background: body.abstained ? '#fef3c7' : '#ecfdf5' }}>
        {body.answer}
      </p>
      <h3>근거 (검색 후보 {body.sources.length}건)</h3>
      {body.sources.length === 0 ? <p id="no-sources">표시할 근거가 없습니다.</p> : (
        <ol id="sources">
          {body.sources.map((s) => (
            <li key={s.id} data-source-id={s.id} data-cited={String(s.cited)}>
              {s.cited ? '[인용] ' : ''}{s.source} · {s.page}쪽 · 유사도 {s.similarity ?? '-'} · <code>{s.id}</code>
            </li>
          ))}
        </ol>
      )}
      <p id="validation" style={{ fontSize: 13 }}>
        검증: 스키마 {body.validation?.schema} · 출처 ID {body.validation?.source_ids} · 의미적 근거 {body.validation?.semantic_grounding}
        {body.validation?.reason ? ` · ${body.validation.reason}` : ''}
        {body.validation?.model_finish_reason ? ` (종료 사유 ${body.validation.model_finish_reason})` : ''}
      </p>
      {body.validation?.violations && (
        <ul id="validation-violations" style={{ fontSize: 12 }}>
          {body.validation.violations.map((code) => <li key={code}>{code}</li>)}
        </ul>
      )}
      {body.validation?.errors && (
        <ul id="validation-errors" style={{ fontSize: 12 }}>
          {body.validation.errors.map((e, i) => <li key={i}>{e.loc} · {e.type}</li>)}
        </ul>
      )}
      <p id="usage" style={{ fontSize: 13 }}>
        외부 호출: 임베딩 {body.usage?.embedding_calls ?? 0} · LLM {body.usage?.llm_calls ?? 0}
      </p>
    </div>
  );
}

// 17.4 교육용: 합성 입력으로 invoke / batch / ainvoke / stream을 서버에서 실행한 결과 (외부 호출 0)
function LabPanel() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);

  async function runModes() {
    setBusy(true);
    try {
      const response = await fetch('/api/lab/modes', { method: 'POST' });
      setData(response.ok ? await response.json() : { error: `HTTP ${response.status}` });
    } catch {
      setData({ error: 'network' });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section style={{ marginTop: 32, borderTop: '1px solid #ddd', paddingTop: 16 }}>
      <h2>실행 방식 비교 (FIXTURE · 17.4)</h2>
      <button id="lab-run" type="button" onClick={runModes} disabled={busy}>{busy ? '실행 중' : 'invoke / batch / ainvoke / stream 실행'}</button>
      {data?.error && <p role="alert">{data.error}</p>}
      {data?.runs && (
        <table id="lab-table" style={{ marginTop: 8, fontSize: 13 }}>
          <thead><tr><th>방식</th><th>출력 수</th><th>시간(ms)</th><th>invoke와 동일</th></tr></thead>
          <tbody>
            {['invoke', 'batch', 'ainvoke'].map((k) => (
              <tr key={k} data-run={k}><td>{k}</td><td>{data.runs[k].outputs}</td><td>{data.runs[k].ms}</td><td>{String(data.runs[k].same_as_invoke ?? '-')}</td></tr>
            ))}
            <tr data-run="stream"><td>stream</td><td>{data.runs.stream.pieces} 조각</td><td>첫 조각 {data.runs.stream.first_piece_ms} / 전체 {data.runs.stream.total_ms}</td><td>{String(data.runs.stream.joined_equals_invoke)}</td></tr>
          </tbody>
        </table>
      )}
      {data?.runs && <p style={{ fontSize: 12 }}>외부 호출 {data.external_calls} · 순서 보존 {String(data.order_preserved)} · 실패 처리 {data.failure_handling.join(', ')} · {data.runs.stream.note}</p>}
    </section>
  );
}

function App() {
  const [question, setQuestion] = useState('');
  const [mode, setMode] = useState('MOCK');
  const [token, setToken] = useState('');
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  // 질문 버튼 클릭(form submit) 시 실행되는 이벤트 처리 함수
  async function ask(e) {
    e.preventDefault();
    setBusy(true);
    try {
      setResult(await callQuery(question, mode === 'LIVE', token, mode === 'FIXTURE'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ maxWidth: 760, margin: '40px auto', padding: 24, fontFamily: 'system-ui' }}>
      <h1>산업안전 AI — Chapter 02 LangChain Reference</h1>
      <p>교육용 파일럿 · 현장 안전 판단을 대체하지 않습니다.</p>
      <form onSubmit={ask}>
        <textarea id="question" required maxLength={1000} value={question} onChange={(e) => setQuestion(e.target.value)} style={{ width: '100%' }} />
        <p>
          {[['MOCK', 'MOCK (기존 계약, 검색·모델 없음)'], ['FIXTURE', 'FIXTURE (합성 근거 + LCEL)'], ['LIVE', 'LIVE (승인된 환경만)']].map(([value, label]) => (
            <label key={value} style={{ marginRight: 12 }}>
              <input type="radio" name="mode" value={value} checked={mode === value} onChange={() => setMode(value)} /> {label}
            </label>
          ))}
        </p>
        {mode === 'LIVE' && <input id="token" type="password" autoComplete="off" placeholder="PoC token" value={token} onChange={(e) => setToken(e.target.value)} />}
        <button id="ask" disabled={busy}>{busy ? '실행 중' : '질문'}</button>
      </form>
      {busy && <p id="progress" role="status">요청 처리 중…</p>}
      {result && (
        <section>
          <p id="status" role="status" data-kind={result.kind} data-http-status={result.status ?? ''}
             style={{ fontWeight: 600, color: result.ok ? '#14532d' : '#991b1b' }}>
            {statusLine(result)}
            {result.traceId ? ` · trace_id=${result.traceId}` : ''}
          </p>
          <AnswerView body={result.body} />
          {result.body !== null && (
            <details><summary>응답 JSON</summary><pre id="body" style={{ whiteSpace: 'pre-wrap', fontSize: 12 }}>{JSON.stringify(result.body, null, 2)}</pre></details>
          )}
        </section>
      )}
      <LabPanel />
    </main>
  );
}

createRoot(document.getElementById('root')).render(<App />);
