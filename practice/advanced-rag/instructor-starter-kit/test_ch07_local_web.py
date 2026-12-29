"""Offline contract tests: real LangGraph/FastAPI tool wrappers; mocked provider/DB only."""
import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
import ch07_local_api as lab


def call(name, args, call_id):
    return AIMessage(content="", tool_calls=[{"name":name,"args":args,"id":call_id}])


def evidence(label):
    return {"id":label,"chunk_id":lab.IDS[label],"source":lab.SOURCE,"page":1,"text":lab.DOCS[label]}


@pytest.fixture
def client(monkeypatch):
    for k,v in {"CH07_LOCAL_ENABLED":"1","RAG_DB_BACKEND":"postgres","POC_TOKEN":"offline-token",
                "CHAT_MODEL":"offline-model","OPENAI_API_KEY":"not-a-real-key","CH07_LOCAL_MAX_CALLS":"30"}.items():
        monkeypatch.setenv(k,v)
    for k in lab.TRACE_FLAGS:
        monkeypatch.setenv(k,"false")
    monkeypatch.setattr(lab,"COUNTS",{"model":0,"embedding":0})
    monkeypatch.setattr(lab,"ready",lambda:True)
    with TestClient(lab.app,headers={"Authorization":"Bearer offline-token"}) as c:
        yield c


def run(client,question,budget=2,lane="query",case="digital"):
    r=client.post("/api/ch07/run",json={"lane":lane,"question":question,"budget":budget,"case":case})
    assert r.status_code==200,r.text
    return r.json()


def test_model_selects_two_tools_and_final_answer(client,monkeypatch):
    choices=iter([call("keyword_search",{"query":"안전대 실제 수량","k":1},"c1"),
                  call("hybrid_search",{"query":"안전대 관리 절차","k":2},"c2"),
                  AIMessage(content=json.dumps({"answers":{"FALL-01":"8개","MGMT-01":"사용 전 점검"}},ensure_ascii=False))])
    def model(messages,tools):
        lab.reserve("model")
        if isinstance(messages[-1],ToolMessage):
            assert messages[-1].tool_call_id in ("c1","c2")
        message=next(choices)
        if message.tool_calls:
            assert message.tool_calls[0]["name"] in tools
        else:
            assert not tools
        return message
    def retrieve(query,k,hybrid):
        if hybrid:
            lab.reserve("embedding")
            return [evidence("MGMT-01")]
        return [evidence("FALL-01")]
    monkeypatch.setattr(lab,"model_call",model)
    monkeypatch.setattr(lab,"retrieve",retrieve)
    r=run(client,"안전대 실제 수량과 관리 절차")
    assert r["status"]=="COMPLETED" and r["answer"]=="8개 / 사용 전 점검"
    assert [t["tool"] for t in r["trace"]]==["keyword_search","hybrid_search"]
    assert [t["call_id"] for t in r["trace"]]==["c1","c2"]
    assert {x["id"] for x in r["sources"]}=={"FALL-01","MGMT-01"}
    assert r["provider_attempts"]=={"model":3,"embedding":1}


def test_budget_and_citation_gate(client,monkeypatch):
    def model(messages,tools):
        lab.reserve("model")
        if tools:
            return call("keyword_search",{"query":"안전대 실제 수량","k":1},"c1")
        return AIMessage(content='{"answers":{"FALL-01":"8개","MGMT-01":"사용 전 점검"}}')
    monkeypatch.setattr(lab,"model_call",model)
    monkeypatch.setattr(lab,"retrieve",lambda *a:[evidence("FALL-01")])
    r=run(client,"안전대 실제 수량과 관리 절차",1)
    assert r["status"]=="ABSTAINED" and r["calls"]==1 and r["sources"]==[]
    r=run(client,"날씨")
    assert r["calls"]==0 and r["provider_attempts"]=={"model":0,"embedding":0}


def test_disallowed_tool_and_seed_reject(client,monkeypatch):
    monkeypatch.setattr(lab,"model_call",lambda *a:call("delete_document",{},"bad"))
    monkeypatch.setattr(lab,"retrieve",lambda *a:pytest.fail("retrieval must not execute"))
    monkeypatch.setattr(lab,"seed",lambda:pytest.fail("seed must not execute"))
    r=run(client,"안전대 실제 수량")
    assert r["reason"]=="TOOL_NOT_ALLOWED" and r["calls"]==0
    r=client.post("/api/ch07/seed",json={"approve":False}).json()
    assert r["status"]=="REJECTED" and r["writes"]==0


def test_local_parser_with_mocked_model(client,monkeypatch):
    def model(messages,tools):
        lab.reserve("model")
        name="pypdf_probe" if "pypdf_probe" in tools else "pypdfium2_probe"
        return call(name,{"artifact_id":"SYN-PDF-01"},name)
    monkeypatch.setattr(lab,"model_call",model)
    r=run(client,"",lane="parser",case="fallback")
    assert r["status"]=="WAITING_APPROVAL" and r["calls"]==2
    assert r["trace"][0]["injected_fault"] and r["trace"][1]["quality_ok"]
    r=run(client,"",lane="parser",case="blank")
    assert r["status"]=="ABSTAINED" and r["calls"]==2
    assert r["provider_attempts"]["embedding"]==0
