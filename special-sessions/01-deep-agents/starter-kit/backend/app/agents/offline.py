"""오프라인 모드(외부 API 호출 없음): 강의 리허설·브라우저 E2E·오프라인 시험용.

SS01_AGENT_MODE=fixture 로 서버를 띄우면 실제 LLM 대신 ScriptedAgentModel(정해진 순서로 도구를 호출하는 가짜 모델)과
DB 키워드 검색기(임베딩 API 미사용)를 쓴다. 판단 품질을 보여 주는 모드가 아니라, 같은 서버 코드 경로
(Deep Agents 그래프, Subagent, 파일시스템, HITL, 승인, SSE)를 결정적으로 재현하는 모드다. 화면에도 이를 표시한다.
"""
from __future__ import annotations

from app import db
from app.retrieval import Evidence


class KeywordRetriever:
    """고정 키워드(기본 '비계')로 DB 본문을 ILIKE 검색한다. 점수는 고정값(0.9) — 실제 유사도가 아니다."""
    keyword = "비계"
    empty = False

    def search(self, query, k=5, categories=None, documents=None):
        if self.empty:
            return []
        rows = db.fetch_all("""SELECT c.chunk_id, c.document_id, d.title, d.publisher, d.category, c.page,
                                      c.content AS text, d.source_url
                               FROM chunks c JOIN documents d USING (document_id)
                               WHERE c.retired_at IS NULL AND c.content ILIKE %s ORDER BY c.chunk_id LIMIT %s""", (f"%{self.keyword}%", k))
        return [Evidence(**r, score=0.9) for r in rows]


class EmptyRetriever(KeywordRetriever):
    empty = True


def enable(script: str = "demo", delay_s: float = 0.0) -> None:
    from app import runs
    from app.agents.fixture_model import ScriptedAgentModel
    runs.set_factories(lambda: ScriptedAgentModel(script=script, delay_s=delay_s), KeywordRetriever)
