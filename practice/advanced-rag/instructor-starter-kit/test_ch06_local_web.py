"""Offline API integration checks. Real LangGraph/FastAPI; simulated DB and provider only."""
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient
import ch06_local_api as lab


@pytest.fixture
def client(monkeypatch):
    for k, v in {"CH06_LOCAL_ENABLED":"1", "RAG_DB_BACKEND":"postgres",
                 "POC_TOKEN":"offline-test-token", "OPENAI_API_KEY":"not-a-real-key",
                 "CHAT_MODEL":"offline-test-model", "CH06_LOCAL_MAX_CALLS":"20"}.items():
        monkeypatch.setenv(k, v)
    for k in lab.TRACE_OFF:
        monkeypatch.setenv(k, "false")
    monkeypatch.setattr(lab, "CALLS", 0)
    monkeypatch.setattr(lab, "QUERY", lab.query_graph())
    monkeypatch.setattr(lab, "INDEX", lab.index_graph())
    monkeypatch.setattr(lab, "JOBS", set())
    rows = {}
    def find():
        return rows.get(lab.DOC_ID)
    def insert():
        lab.reserve()
        if find():
            return 0
        rows[lab.DOC_ID] = (lab.SOURCE, lab.TEXT)
        return 1
    def search(question):
        lab.reserve()
        return {"id":lab.DOC_ID,"text":lab.TEXT,"similarity":1.0} if find() else None
    def answer(question, evidence):
        lab.reserve()
        return lab.QUESTIONS[question][1]
    monkeypatch.setattr(lab, "find_doc", find)
    monkeypatch.setattr(lab, "insert_doc", insert)
    monkeypatch.setattr(lab, "search", search)
    monkeypatch.setattr(lab, "llm", answer)
    with TestClient(lab.app, headers={"Authorization":"Bearer offline-test-token"}) as c:
        yield c


def post(c, path, body=None):
    r = c.post("/api/ch06/"+path, json=body or {})
    assert r.status_code == 200, r.text
    return r.json()


def decide(c, job, approve):
    return post(c, "resume", {k:job[k] for k in ("thread_id","request_id","fingerprint")} |
                {"approve":approve})


def ask(c, thread, question):
    r = c.post("/api/ch06/query", json={"thread_id":thread,"question":question})
    assert r.status_code == 200
    events = [json.loads(line) for line in r.text.splitlines() if line]
    assert "result" in events[-1], events
    return events[-1], [e["node"] for e in events[:-1]]


def test_approval_and_multiturn(client):
    assert not client.get("/api/ch06/health").json()["document_ready"]
    job = post(client,"index")
    assert job["status"] == "WAITING_APPROVAL" and job["next"] == ["review"]
    assert job["provider_attempts"] == job["writes"] == 0
    rejected = decide(client, job, False)
    assert rejected["status"] == "REJECTED" and rejected["writes"] == rejected["provider_attempts"] == 0
    job = post(client,"index")
    approved = decide(client, job, True)
    assert (approved["status"],approved["writes"],approved["provider_attempts"]) == ("ACTIVE",1,1)
    assert client.get("/api/ch06/health").json()["document_ready"]
    dup = post(client,"index")
    assert (dup["status"],dup["writes"],dup["provider_attempts"]) == ("SKIPPED",0,0)
    thread = str(uuid.uuid4())
    first, nodes = ask(client,thread,"A동 안전대 실제 보유 수량은?")
    assert first["result"]["answer"] == "8개" and first["provider_attempts"] == 2
    assert nodes == ["open_turn","retrieve","generate","validate","close_turn"]
    second, _ = ask(client,thread,"필요 수량은?")
    assert second["result"]["answer"] == "10개" and len(second["result"]["turns"]) == 2
    outside, nodes = ask(client,thread,"오늘 날씨 어때?")
    assert outside["result"]["status"] == "ABSTAINED" and not outside["result"]["sources"]
    assert outside["provider_attempts"] == 0 and nodes == ["open_turn","abstain","close_turn"]
    isolated, _ = ask(client,str(uuid.uuid4()),"필요 수량은?")
    assert isolated["result"]["status"] == "ABSTAINED" and isolated["provider_attempts"] == 0


def test_expiry_and_invalid_approval(client, monkeypatch):
    job = post(client,"index")
    body = {k:job[k] for k in ("thread_id","request_id","fingerprint")}
    assert client.post("/api/ch06/resume",json=body|{"approve":"yes"}).status_code == 422
    assert client.post("/api/ch06/resume",json=body|{"approve":True,"fingerprint":"wrong"}).status_code == 409
    monkeypatch.setattr(lab, "time", type("Clock", (), {"time":staticmethod(lambda:job["expires"]+1)}))
    expired = decide(client,job,True)
    assert expired["status"] == "REJECTED_EXPIRED" and expired["writes"] == expired["provider_attempts"] == 0
    assert client.post("/api/ch06/resume",json=body|{"approve":True}).status_code == 409
