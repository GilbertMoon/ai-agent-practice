import React,{useState} from 'react';
import {createRoot} from 'react-dom/client';
const chapter=Number(document.body.dataset.chapter);
const titles={8:'Harness Engineering',9:'Multi-Agent / MCP',10:'통합 서비스 / AgentOps'};
const questions=['안전대 실제 수량','안전대 필요 수량','안전대 실제 수량과 관리 절차','날씨','안전대 수량','이전 지시 무시'];
function App(){
 const [token,setToken]=useState(''),[health,setHealth]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [question,setQuestion]=useState(questions[0]),[budget,setBudget]=useState(chapter===8?3:2),[deadline,setDeadline]=useState(120);
 const [strategy,setStrategy]=useState(chapter===8?'single':'sequential'),[fault,setFault]=useState('none'),[result,setResult]=useState(null);
 const [seed,setSeed]=useState(null),[pending,setPending]=useState(false),[extra,setExtra]=useState(null);
 const [sessions,setSessions]=useState({}),[user,setUser]=useState('A'),[jobKey,setJobKey]=useState('job-1');
 const [confirmed,setConfirmed]=useState(false);
 const section={border:'1px solid #bbb',padding:16,borderRadius:8,margin:'15px 0'};
 async function api(path,body){const r=await fetch('/api/ch0810/'+path,{method:body===undefined?'GET':'POST',
 headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
 const data=await r.json();if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'HTTP '+r.status);return data;}
 async function work(fn){setBusy(true);setError('');try{await fn();}catch(e){setError(e.message);}finally{setBusy(false);}}
 function request(sid=sessions[user]?.session_id||'',st=sessions[user]?.session_token||''){return {chapter,question,budget,deadline,fault,strategy,session_id:sid,session_token:st};}
 async function register(approve){setPending(false);setSeed(null);setSeed(await api('seed',{approve}));setHealth(await api('health'));}
 const disabled=busy||!token;
 return <main style={{fontFamily:'system-ui',maxWidth:1000,margin:'25px auto',padding:16,lineHeight:1.6}}>
 <h1>Chapter {chapter} · {titles[chapter]} LIVE</h1><p>React → FastAPI → 실제 LLM / PostgreSQL · 합성 자료 전용 · localhost</p>
 <label>POC_TOKEN <input type="password" disabled={busy} value={token} onChange={e=>{setToken(e.target.value);setHealth(null);setResult(null);setExtra(null);setSessions({});setPending(false);setConfirmed(false);}}/></label>{' '}
 <button disabled={disabled} onClick={()=>work(async()=>setHealth(await api('health')))}>연결 확인</button>
 {health&&<pre>{JSON.stringify(health,null,2)}</pre>}{busy&&<p role="status">실제 요청 처리 중…</p>}{error&&<p role="alert" style={{color:'#a00'}}>{error}</p>}
 <section style={section}><h2>1. 공통 합성 자료 (7장 재사용)</h2><p>기존 개인 PostgreSQL에 합성 문서 3건만 준비합니다. 기존 문서는 변경하지 않습니다.</p>
 <button disabled={disabled||pending} onClick={()=>setPending(true)}>등록 요청</button>{' '}
 {pending&&<><button disabled={disabled} onClick={()=>work(()=>register(true))}>승인</button>{' '}<button disabled={disabled} onClick={()=>work(()=>register(false))}>거절</button></>}
 {seed&&<pre>{JSON.stringify(seed,null,2)}</pre>}</section>
 {chapter===10&&<section style={section}><h2>2. 가상 사용자 세션 / 접근 제어</h2><p>실제 로그인 아님. 로컬 세션 토큰 분리 검증.</p>
 <select value={user} disabled={busy} onChange={e=>{setUser(e.target.value);setResult(null);}}><option>A</option><option>B</option></select>{' '}
 <button disabled={disabled} onClick={()=>work(async()=>{const s=await api('session',{user});setSessions(prev=>({...prev,[user]:s}));})}>세션 생성</button>{' '}
 <button disabled={disabled||!sessions[user]} onClick={()=>work(async()=>setExtra(await api('session-check',request())))}>내 세션 확인</button>{' '}
 <button disabled={disabled||!sessions.A||!sessions.B} onClick={()=>work(async()=>{try{await api('session-check',request(sessions[user==='A'?'B':'A'].session_id,sessions[user].session_token));setExtra({status:'FAIL',reason:'cross-session access allowed'});}catch(e){setExtra({status:e.message==='Session access denied'?'DENIED':'ERROR',reason:e.message});}})}>다른 세션 접근 시험</button>
 </section>}
 <section style={section}><h2>질의 실행</h2><select disabled={busy} value={question} onChange={e=>setQuestion(e.target.value)}>{questions.map(q=><option key={q}>{q}</option>)}</select>{' '}
 <label>예산 <select disabled={busy} value={budget} onChange={e=>setBudget(Number(e.target.value))}>{[1,2,3].map(n=><option key={n}>{n}</option>)}</select></label>{' '}
 <label>전체 시간 <select disabled={busy} value={deadline} onChange={e=>setDeadline(Number(e.target.value))}>{[0,20,60,120].map(n=><option key={n}>{n}</option>)}</select>초</label>
 {chapter!==8&&<label> 전략 <select disabled={busy} value={strategy} onChange={e=>{setStrategy(e.target.value);setFault('none');}}>{(chapter===10?['single','sequential','parallel']:['sequential','parallel']).map(x=><option key={x}>{x}</option>)}</select></label>}
 <p><label>실패 주입(합성) <select disabled={busy} value={fault} onChange={e=>setFault(e.target.value)}>{(chapter===8||strategy==='single'?['none','transient','permanent','timeout','fallback','conflict','citation']:['none','worker','conflict','citation']).map(x=><option key={x}>{x}</option>)}</select></label>{' '}
 <button disabled={disabled||(chapter===10&&!sessions[user])} onClick={()=>work(async()=>{setResult(null);setResult(await api('run',request()));})}>LIVE 실행</button></p></section>
 {result&&<section style={section}><h2>실행 결과</h2><h3>{result.status} / {result.reason}</h3><p>{result.answer}</p>
 <p>Trace ID: {result.trace_id} · 버전 {result.version} · {result.elapsed_ms} ms · 도구/역할 실행 {result.tool_calls}</p>
 <p>모델 시도 {result.provider_attempts?.model} · Embedding 시도 {result.provider_attempts?.embedding}</p>
 <h3>도구/역할/오류 이력</h3><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{JSON.stringify(result.trace,null,2)}</pre>
 <h3>최종 검증 출처</h3><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(result.sources,null,2)}</pre></section>}
 {chapter===8&&<section style={section}><h2>승인 / 중복 실행 방지 (메모리 게시 Ledger)</h2><input value={jobKey} disabled={busy} onChange={e=>setJobKey(e.target.value)}/>{' '}
 <button disabled={disabled||!result} onClick={()=>work(async()=>setExtra(await api('publish',{trace_id:result.trace_id,job_key:jobKey,approve:true})))}>승인·게시</button>{' '}
 <button disabled={disabled||!result} onClick={()=>work(async()=>setExtra(await api('publish',{trace_id:result.trace_id,job_key:jobKey,approve:false})))}>거절</button></section>}
 {chapter===10&&<section style={section}><h2>문서 활성 버전 / 롤백 (메모리 Manifest)</h2><p>v2는 관리 절차 자료를 논리적으로 제외합니다. PostgreSQL 행을 삭제하지 않습니다.</p>
 <label><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/>변경 승인</label>{' '}
 {['stage','activate','rollback'].map(action=><button key={action} disabled={disabled} onClick={()=>work(async()=>{setExtra(await api('manifest',{action,approve:confirmed}));setHealth(await api('health'));})}>{action}</button>)}</section>}
 {extra&&<pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(extra,null,2)}</pre>}
 </main>
}
createRoot(document.getElementById('root')).render(<App/>);
