"""출처 검증 경계 테스트(합성 데이터, 외부 호출 없음). 실행: python -m unittest discover -s tests -t .

validate_sources()가 비교하는 대상은 '검색 후보 전체'가 아니라 '모델에 전달한 Context의 evidence'다.
1. 후보에 있고 Context에도 포함된 출처를 인용 → PASS
2. 후보에는 있지만 Context 정책으로 제외된 출처를 인용 → UNKNOWN_SOURCE
3. 처음부터 후보에 없는 출처를 인용 → UNKNOWN_SOURCE
기능 코드는 바꾸지 않고 현재 동작을 고정한다.
"""
import json
import socket
import unittest

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from ch03_example.chain import generate_answer
from ch03_example.context import POLICIES, build_context
from ch03_example.pipeline import make_retriever
from ch03_example.retriever import document_to_row
from ch03_example.store import build_index

QUESTION = "안전대 착용 상태 점검은 어떻게 하나요?"


def model_citing(source_id: str) -> RunnableLambda:
    """항상 source_id 하나를 인용하는 합성 모델."""
    def call(_prompt_value):
        return AIMessage(content=json.dumps(
            {"answer": f"점검한다. [출처: {source_id}]", "sources": [source_id], "abstained": False},
            ensure_ascii=False))
    return RunnableLambda(call)


class TestSourceBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._socket = socket.socket

        def blocked(*a, **k):
            raise AssertionError("network access is not allowed in this example")
        socket.socket = blocked
        index, _ = build_index()
        docs = make_retriever(index).invoke(QUESTION)
        cls.rows = [document_to_row(d) for d in docs]
        cls.ctx = build_context(cls.rows, POLICIES["budget"])
        cls.selected = {e["id"] for e in cls.ctx.evidence}

    @classmethod
    def tearDownClass(cls):
        socket.socket = cls._socket

    def test_budget_context_is_a_strict_subset_of_candidates(self):
        self.assertEqual(len(self.rows), 4)
        self.assertEqual(len(self.ctx.evidence), 2)
        self.assertTrue(self.selected < {r["id"] for r in self.rows})

    def test_citing_a_context_source_passes(self):
        out = generate_answer(QUESTION, self.ctx.evidence, model_citing(self.ctx.evidence[0]["id"]))
        self.assertFalse(out["abstained"])
        self.assertEqual(out["validation"],
                         {"schema": "PASS", "source_ids": "PASS", "semantic_grounding": "NOT_VERIFIED"})

    def test_citing_a_candidate_excluded_from_context_is_unknown_source(self):
        excluded = [r["id"] for r in self.rows if r["id"] not in self.selected]
        self.assertEqual(len(excluded), 2)
        for source_id in excluded:
            out = generate_answer(QUESTION, self.ctx.evidence, model_citing(source_id))
            self.assertTrue(out["abstained"])
            self.assertEqual(out["cited_ids"], [])
            self.assertEqual(out["validation"]["reason"], "UNKNOWN_SOURCE")
            self.assertEqual(out["validation"]["source_ids"], "FAIL")
            self.assertEqual(out["validation"]["semantic_grounding"], "NOT_VERIFIED")

    def test_citing_a_source_that_was_never_a_candidate_is_unknown_source(self):
        never = "never-retrieved-0000"
        self.assertNotIn(never, {r["id"] for r in self.rows})
        out = generate_answer(QUESTION, self.ctx.evidence, model_citing(never))
        self.assertTrue(out["abstained"])
        self.assertEqual(out["validation"]["reason"], "UNKNOWN_SOURCE")


if __name__ == "__main__":
    unittest.main()
