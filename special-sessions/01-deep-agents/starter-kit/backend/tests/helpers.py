"""시험 공용 도우미(가짜 임베딩·실행 행 만들기). 외부 호출 없음."""
from __future__ import annotations

import hashlib
import uuid

from app import db
from app.indexing.embedder import EmbeddingStats

DIM = 1536


def one_hot(i: int, dim: int = DIM) -> list[float]:
    v = [0.0] * dim
    v[i % dim] = 1.0
    return v


class FakeEmbedder:
    """텍스트 해시로 정해지는 단위 벡터. 같은 텍스트 → 같은 벡터(유사도 1), 다른 텍스트 → 대개 직교(유사도 0)."""
    model = "fake-embedding"
    dim = DIM

    def __init__(self):
        self.stats = EmbeddingStats()

    def embed(self, texts):
        self.stats.calls += 1
        self.stats.inputs += len(texts)
        self.stats.outputs += len(texts)
        return [one_hot(int(hashlib.sha256(t.encode()).hexdigest(), 16)) for t in texts]

    def embed_query(self, text):
        return self.embed([text])[0]


def processed(user_id: str, e, decision: str = "ACTION") -> str:
    """이벤트 e를 user가 이미 처리한 것처럼 DB에 기록한다(사전 판단 시험용). run_id 반환."""
    from app import runs
    from app.events import register
    reg = register(e)
    run_id = str(uuid.uuid4())
    with db.transaction() as c:
        c.execute("""INSERT INTO runs (run_id, user_id, event_id, event_version, status, path, decision, reason_code)
                     VALUES (%s,%s,%s,%s,'COMPLETED','agent',%s,'TEST')""",
                  (run_id, user_id, e.event_id, e.version, decision))
        runs._upsert_state(c, user_id, e.event_id, e.version, reg.material_hash, decision, run_id)
    return run_id


def raise_if_todo(run_id: str) -> None:
    """실행이 아직 구현하지 않은 TODO에서 멈췄으면(FAILED + '[TODO ' 메시지) NotImplementedError로 바꾼다.
    결과 표에 FAIL(구현했지만 틀림)이 아니라 TODO('먼저 필요 → [TODO x-y]')로 보이게 하기 위해서다."""
    run = db.fetch_one("SELECT status, error FROM runs WHERE run_id=%s", (run_id,)) or {}
    msg = str((run.get("error") or {}).get("message") or "")
    if run.get("status") == "FAILED" and "[TODO " in msg:
        raise NotImplementedError(msg)


def running_run(user_id: str, e) -> str:
    """Agent가 실행 중인 run 행을 만든다(Tool 단위 시험용)."""
    from app.events import register
    register(e)
    run_id = str(uuid.uuid4())
    db.execute("""INSERT INTO runs (run_id, user_id, event_id, event_version, status, path, thread_id)
                  VALUES (%s,%s,%s,%s,'RUNNING','agent',%s)""", (run_id, user_id, e.event_id, e.version, run_id))
    return run_id
