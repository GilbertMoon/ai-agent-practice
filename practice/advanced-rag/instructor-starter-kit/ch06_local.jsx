import React, {useState} from 'react';
import {createRoot} from 'react-dom/client';

const questions = ['A동 안전대 실제 보유 수량은?', '필요 수량은?', 'A동 안전대 필요 수량은?', '오늘 날씨 어때?', 'B동 소화기 수량은?'];
function App(){
  const [token,setToken]=useState(''), [thread,setThread]=useState(()=>crypto.randomUUID());
  const [question,setQuestion]=useState(questions[0]), [busy,setBusy]=useState(false);
  const [health,setHealth]=useState(null), [job,setJob]=useState(null), [nodes,setNodes]=useState([]);
  const [result,setResult]=useState(null), [error,setError]=useState('');
  const headers=()=>({'Authorization':'Bearer '+token,'Content-Type':'application/json'});
  async function json(path,body){
    const response=await fetch('/api/ch06/'+path,{method:body===undefined?'GET':'POST',headers:headers(),
      ...(body===undefined?{}:{body:JSON.stringify(body)})});
    const data=await response.json();
    if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'HTTP '+response.status);
    return data;
  }
  async function run(fn){
    setBusy(true);setError('');
    try{await fn();}catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function ask(){
    setNodes([]);setResult(null);
    const r=await fetch('/api/ch06/query',{method:'POST',headers:headers(),body:JSON.stringify({thread_id:thread,question})});
    if(!r.ok||!r.body)throw Error('Query HTTP '+r.status);
    const reader=r.body.getReader(),decoder=new TextDecoder();let pending='', completed=false;
    function event(line){
      if(!line.trim())return;
      const item=JSON.parse(line);
      if(item.node)setNodes(prev=>[...prev,item.node]);
      if(item.result){completed=true;setResult({...item.result,provider_attempts:item.provider_attempts});}
      if(item.error)throw Error(item.error);
    }
    try{
      while(true){const {value,done}=await reader.read();
        pending+=decoder.decode(value,{stream:!done});
        const lines=pending.split('\n');pending=lines.pop();for(const line of lines)event(line);
        if(done){event(pending);if(!completed)throw Error('실행 결과 없이 연결이 종료되었습니다. 서버 상태를 확인하세요.');break;}
      }
    }finally{reader.releaseLock();}
  }
  const pending=job?.status==='WAITING_APPROVAL'&&job?.next?.length>0;
  async function decide(approve){try{setJob(await json('resume',{thread_id:job.thread_id,request_id:job.request_id,
    fingerprint:job.fingerprint,approve}));}catch(e){setJob(null);throw Error(e.message+' — 연결 확인 후 등록 상태를 확인하세요.');}}
  const section={border:'1px solid #ccc',borderRadius:10,padding:18,margin:'16px 0'};
  return <main style={{fontFamily:'system-ui',maxWidth:850,margin:'30px auto',padding:16,lineHeight:1.6}}>
    <h1>Chapter 06 · 로컬 웹 통합 실습</h1>
    <p>React → FastAPI → LangGraph → PostgreSQL/pgvector + 실제 LLM</p>
    <p>교육용 합성 자료 전용 · localhost 단일 사용자 · Checkpoint는 메모리 · Supabase REST/Vercel 없음</p>
    <label>실습용 POC_TOKEN <input type="password" value={token} onChange={e=>setToken(e.target.value)} disabled={busy}/></label>{' '}
    <button disabled={busy||!token} onClick={()=>run(async()=>setHealth(await json('health')))}>연결 확인</button>
    {health&&<pre>{JSON.stringify(health,null,2)}</pre>}
    {error&&<p role="alert" style={{color:'#a00'}}>{error}</p>}
    <section style={section}><h2>1. 문서 등록 및 승인</h2>
      <p>합성 자료: A동 안전대 실제 보유 수량 8개, 필요 수량 10개. 승인 전 Embedding 호출 및 쓰기는 0입니다.</p>
      <button disabled={busy||!token||pending} onClick={()=>run(async()=>setJob(await json('index',{})))}>등록 요청</button>{' '}
      <button disabled={busy||!pending} onClick={()=>run(()=>decide(true))}>승인</button>{' '}
      <button disabled={busy||!pending} onClick={()=>run(()=>decide(false))}>거절</button>
      {pending&&<p>승인 만료: {new Date(job.expires*1000).toLocaleTimeString()} (5분)</p>}
      {job&&<pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(job,null,2)}</pre>}
    </section>
    <section style={section}><h2>2. 조건 분기 · 여러 턴 · 실행 이벤트</h2>
      <button disabled={busy} onClick={()=>{setThread(crypto.randomUUID());setResult(null);setNodes([]);}}>새 Thread</button>
      <p>Thread: {thread}</p>
      <select value={question} disabled={busy} onChange={e=>setQuestion(e.target.value)}>{questions.map(q=><option key={q}>{q}</option>)}</select>{' '}
      <button disabled={busy||!token} onClick={()=>run(ask)}>질문 실행</button>
      <p>실행 Node: {nodes.join(' → ')||'대기'}</p>
      {result&&<><h3>{result.status}: {result.answer}</h3><p>출처: {result.sources.join(', ')||'없음'} · 이번 호출 시도: {result.provider_attempts}</p>
      <h3>최근 턴 기록</h3><ol>{result.turns.map((t,i)=><li key={i}>{t.question} — {t.status} / {t.answer}</li>)}</ol></>}
    </section>
  </main>;
}
createRoot(document.getElementById('root')).render(<App/>);
