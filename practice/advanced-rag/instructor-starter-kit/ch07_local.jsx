import React, {useState} from 'react';
import {createRoot} from 'react-dom/client';
const questions=['안전대 실제 수량','안전대 필요 수량','안전대 실제 수량과 관리 절차','날씨','안전대 수량'];
function App(){
  const [token,setToken]=useState(''),[question,setQuestion]=useState(questions[0]),[budget,setBudget]=useState(2);
  const [caseName,setCase]=useState('digital'),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [health,setHealth]=useState(null),[seed,setSeed]=useState(null),[result,setResult]=useState(null);
  const [pending,setPending]=useState(false);
  const section={border:'1px solid #ccc',borderRadius:10,padding:18,margin:'16px 0'};
  async function api(path,body){
    const r=await fetch('/api/ch07/'+path,{method:body===undefined?'GET':'POST',
      headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
      ...(body===undefined?{}:{body:JSON.stringify(body)})});
    const data=await r.json();
    if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'HTTP '+r.status);
    return data;
  }
  async function work(fn){setBusy(true);setError('');try{await fn();}catch(e){setError(e.message);}finally{setBusy(false);}}
  async function register(approve){setPending(false);setSeed(null);setSeed(await api('seed',{approve}));setHealth(await api('health'));}
  async function run(lane){setResult(null);setResult(await api('run',{lane,question,case:caseName,budget}));}
  const disabled=busy||!token;
  return <main style={{fontFamily:'system-ui',maxWidth:960,margin:'30px auto',padding:16,lineHeight:1.6}}>
    <h1>Chapter 07 · Agentic RAG LIVE</h1>
    <p>React → FastAPI → LangGraph → 실제 LLM 도구 선택 → PostgreSQL/pgvector</p>
    <p>합성 자료 전용 · 로컬 단일 사용자 · Supabase REST/Vercel 없음</p>
    <label>POC_TOKEN <input type="password" value={token} disabled={busy} onChange={e=>{setToken(e.target.value);setHealth(null);setSeed(null);setResult(null);setPending(false);}}/></label>{' '}
    <button disabled={disabled} onClick={()=>work(async()=>setHealth(await api('health')))}>연결 확인</button>
    {health&&<pre>{JSON.stringify(health,null,2)}</pre>}
    {busy&&<p role="status">실제 요청 실행 중…</p>}{error&&<p role="alert" style={{color:'#a00'}}>{error}</p>}
    <section style={section}><h2>1. 합성 검색 자료 준비</h2>
      <p>안전대 실제 수량 8개, 필요 수량 10개, 관리 절차 사용 전 점검. 별도 ID 3건을 추가할 수 있고 기존 문서를 변경하지 않습니다.</p>
      <button disabled={disabled||pending} onClick={()=>{setPending(true);setSeed(null);}}>등록 요청</button>{' '}
      {pending&&<><button disabled={disabled} onClick={()=>work(()=>register(true))}>승인하고 등록</button>{' '}
      <button disabled={disabled} onClick={()=>work(()=>register(false))}>거절</button><p>승인 전 모델·임베딩·저장 요청 없음.</p></>}
      {seed&&<pre>{JSON.stringify(seed,null,2)}</pre>}
    </section>
    <section style={section}><h2>2. 실제 LLM 검색 도구 선택</h2>
      <label>도구 예산 <select disabled={busy} value={budget} onChange={e=>setBudget(Number(e.target.value))}><option value={1}>1회</option><option value={2}>2회</option></select></label>
      <p><select disabled={busy} value={question} onChange={e=>setQuestion(e.target.value)}>{questions.map(q=><option key={q}>{q}</option>)}</select>{' '}
      <button disabled={disabled} onClick={()=>work(()=>run('query'))}>질문 실행</button></p>
    </section>
    <section style={section}><h2>3. 실제 LLM Parser 선택 · 로컬 진단</h2>
      <select disabled={busy} value={caseName} onChange={e=>setCase(e.target.value)}>
        <option value="digital">디지털 PDF</option><option value="fallback">pypdf 품질 실패 주입</option><option value="blank">빈 PDF (스캔 텍스트 없음 모사)</option>
      </select>{' '}<button disabled={disabled} onClick={()=>work(()=>run('parser'))}>Parser Agent 실행</button>
      <p>실제 로컬 pypdf/pypdfium2 진단. 성공해도 WAITING_APPROVAL에서 종료하며 PDF 저장·전송 없음.</p>
    </section>
    {result&&<section style={section}><h2>4. 실행 결과 · 도구 이력</h2>
      <h3>{result.lane} / {result.status} — {result.reason}</h3><p>{result.answer}</p>
      <p>Node: {(result.nodes||[]).join(' → ')||'없음'}</p>
      <p>도구 실행 시도: {result.calls??'확인 불가'} · 모델: {result.provider_attempts?.model} · 임베딩: {result.provider_attempts?.embedding}</p>
      <h3>Tool Calling / 관찰</h3><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{JSON.stringify(result.trace,null,2)}</pre>
      <h3>검증된 최종 출처</h3><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(result.sources,null,2)}</pre>
    </section>}
  </main>;
}
createRoot(document.getElementById('root')).render(<App/>);
