"""4교시 Build the Product — TODO 4-1 ~ 4-5 (FastAPI TestClient + 대본 모델, 외부 호출 없음)."""
from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app import db
from tests.conftest import event
from tests.helpers import processed

pytestmark = pytest.mark.step4
H = {"X-User-Id": "u-construction"}
OTHER = {"X-User-Id": "u-logistics"}


@pytest.fixture()
def client(fixture_agent):
    fixture_agent("action")
    from app.main import app
    with TestClient(app) as c:
        yield c


def _wait(c, run_id, headers=H, states=("WAITING_APPROVAL", "COMPLETED", "FAILED"), timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get(f"/api/runs/{run_id}", headers=headers).json()
        if r["status"] in states:
            return r
        time.sleep(0.3)
    raise TimeoutError(run_id)


def _sse(c, url):
    events, cur = [], {}
    with c.stream("GET", url) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if not line:
                if cur:
                    events.append(cur)
                cur = {}
                continue
            k, _, v = line.partition(":")
            cur[k] = v.strip()
        if cur:
            events.append(cur)
    return events


# ---------------------------------------------------------------- TODO 4-1
def test_todo_4_1_resume_payload():
    from app.runs import build_resume_payload
    assert build_resume_payload(True, None) == {"decisions": [{"type": "approve"}]}
    r = build_resume_payload(False, "현장 확인 후 재검토")
    assert r["decisions"][0]["type"] == "reject" and "현장 확인 후 재검토" in r["decisions"][0]["message"]
    three = build_resume_payload(True, None, 3)["decisions"]
    assert [d["type"] for d in three] == ["approve", "reject", "reject"], "요청 수만큼 결정을 넣고 추가 요청은 거절합니다."


# ---------------------------------------------------------------- TODO 4-2
def test_todo_4_2_to_sse_message():
    from app.api import to_sse
    m = to_sse({"seq": 5, "type": "plan_updated", "payload": {"todos": []},
                "created_at": datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)})
    assert m.id == "5" and m.event == "plan_updated", "id=str(seq), event=type 입니다."
    assert m.data["seq"] == 5 and m.data["payload"] == {"todos": []} and m.data["created_at"].startswith("2026-12-14")


def test_todo_4_2_stream_endpoint(client):
    from app import runs
    processed("u-construction", event("E01_scaffold_fall_v1.json"))
    rid = runs.submit_event("u-construction", event("E03_scaffold_fall_duplicate_post.json"), run_async=False)["run_id"]
    evs = _sse(client, f"/api/runs/{rid}/stream?user=u-construction")
    types = [e.get("event") for e in evs]
    assert types == ["run_started", "decision_made", "run_completed", "stream_end"], types
    assert [e["id"] for e in evs if "id" in e] == ["1", "2", "3"]
    assert client.get(f"/api/runs/{rid}/stream?user=u-logistics").status_code == 404


# ---------------------------------------------------------------- TODO 4-3
def test_todo_4_3_approve_flow_via_api(client):
    r = client.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"})
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    run = _wait(client, run_id)
    assert run["status"] == "WAITING_APPROVAL", f"승인 대기가 아니라 {run['status']}: {run.get('error')}"
    aid = run["approval"]["approval_id"]
    assert client.post(f"/api/approvals/{aid}/approve", headers=OTHER).status_code == 404, "다른 사용자의 승인은 404"
    assert client.post(f"/api/approvals/{aid}/approve", headers=H, json={"comment": "확인"}).status_code == 202
    done = _wait(client, run_id, states=("COMPLETED", "FAILED"))
    assert done["status"] == "COMPLETED" and done["approval"]["status"] == "EXECUTED", \
        f"승인 후 재개 실패: {done.get('error')}"
    assert len(client.get("/api/outbox", headers=H).json()) == 1, "승인 후에만 Mock Outbox에 1건 기록됩니다."


def test_todo_4_3_reject_flow_via_api(client):
    run_id = client.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
    run = _wait(client, run_id)
    assert run["status"] == "WAITING_APPROVAL", f"승인 대기가 아니라 {run['status']}: {run.get('error')}"
    aid = run["approval"]["approval_id"]
    assert client.post(f"/api/approvals/{aid}/reject", headers=H, json={"comment": "불필요"}).status_code == 202
    done = _wait(client, run_id, states=("COMPLETED", "FAILED"))
    assert done["approval"]["status"] == "REJECTED" and client.get("/api/outbox", headers=H).json() == []


# ---------------------------------------------------------------- TODO 4-4
def test_todo_4_4_sources_section():
    from app.reports import sources_section
    rows = [{"chunk_id": "F01-p001-c00", "score": 0.91, "query": "q"}, {"chunk_id": "F02-p001-c00", "score": 0.5, "query": "q"}]
    chunks = {"F01-p001-c00": {"title": "문서1", "publisher": "발행처", "page": 1, "text": "비계 안전난간 복구", "source_url": "synthetic://F01"},
              "F02-p001-c00": {"title": "문서2", "publisher": "발행처", "page": 1, "text": "추락 사례", "source_url": "synthetic://F02"}}
    lines = sources_section(rows, chunks, {"F01-p001-c00"})
    text = "\n".join(lines)
    assert "미구현" not in text, "[TODO 4-4] 미구현: reports.py의 sources_section을 완성하세요."
    assert lines[0].startswith("- [인용] `F01-p001-c00`") and "p.1" in lines[0] and "0.910" in lines[0]
    assert "[참고] `F02-p001-c00`" in text and "원문: synthetic://F01" in text and "근거 문장:" in text
    assert sources_section([], {}, set()) == ["_검색된 근거 없음_"]


def test_todo_4_4_report_in_api(client):
    run_id = client.post("/api/events/replay", headers=H, json={"file": "E01_scaffold_fall_v1.json"}).json()["run_id"]
    _wait(client, run_id)
    md = client.get(f"/api/runs/{run_id}/report", headers=H).json()["markdown"]
    assert "## 9. 출처" in md and "미구현" not in md, "[TODO 4-4] 미구현: 보고서 출처 절이 자리표시 문구입니다."
    assert "[인용]" in md


# ---------------------------------------------------------------- TODO 4-5
class _Structured:
    def __init__(self, out):
        self.out = out

    def invoke(self, prompt):
        assert "[이벤트(데이터)]" in prompt
        return self.out


class FakeStructuredModel:
    def __init__(self):
        self.calls = 0

    def with_structured_output(self, schema, include_raw=False):
        self.calls += 1
        assert include_raw, "include_raw=True로 원본 메시지(토큰 사용량)도 받으세요."
        parsed = schema(decision="SILENT", reason_code="NOT_RELEVANT", reason_summary="담당 업종과 무관한 이벤트입니다.")
        raw = AIMessage(content="", usage_metadata={"input_tokens": 900, "output_tokens": 100, "total_tokens": 1000})
        return _Structured({"raw": raw, "parsed": parsed, "parsing_error": None})


def test_todo_4_5_single_call_baseline(clean):
    from app import baseline
    from app.agents.offline import KeywordRetriever
    from app.events import register
    e = event("E02_food_mixer_unrelated.json")
    register(e)
    m = FakeStructuredModel()
    out = baseline.run("u-construction", e.event_id, e.version, m, retriever=KeywordRetriever())
    assert m.calls == 1 and out["decision"] == "SILENT" and out["usage"]["model_calls"] == 1
    assert out["usage"]["total_tokens"] == 1000, "raw 메시지의 usage_metadata에서 토큰을 읽습니다."


# ---------------------------------------------------------------- 통합: UI가 쓰는 API 계약
def test_step4_ui_api_contract(client):
    assert client.get("/api/health").json()["status"] == "ok"
    spec = client.get("/openapi.json").json()
    for p in ("/api/events/replay", "/api/runs/{run_id}/stream", "/api/approvals/{approval_id}/approve",
              "/api/approvals/{approval_id}/reject", "/api/runs/{run_id}/report/download"):
        assert p in spec["paths"]
    assert {p["user_id"] for p in client.get("/api/profiles").json()} == {"u-construction", "u-logistics", "u-manufacturing"}
