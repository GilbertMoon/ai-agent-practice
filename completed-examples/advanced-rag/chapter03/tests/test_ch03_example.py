"""Chapter 03 학생 예제 자동 테스트(외부 네트워크·API Key 불필요). 실행: python -m unittest discover -s tests -v"""
import io
import json
import socket
import unittest
from contextlib import redirect_stdout

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

from ch03_example import chunking, fixtures
from ch03_example.__main__ import main
from ch03_example.chain import (RagAnswer, SourceValidationError, generate_answer, ModelCallCounter,
                                validate_sources)
from ch03_example.context import POLICIES, build_context
from ch03_example.pipeline import ask, make_retriever, run_scenarios
from ch03_example.retriever import RetrieverCallRecorder, RowsRetriever
from ch03_example.store import VectorIndex, build_index


class NoNetwork(unittest.TestCase):
    """모든 테스트 동안 소켓 생성을 막는다. 외부 호출이 있으면 실패한다."""

    @classmethod
    def setUpClass(cls):
        cls._socket = socket.socket

        def blocked(*a, **k):
            raise AssertionError("network access is not allowed in this example")
        socket.socket = blocked

    @classmethod
    def tearDownClass(cls):
        socket.socket = cls._socket


class TestDocumentsAndChunks(NoNetwork):
    def test_page_documents_carry_source_metadata(self):
        docs = chunking.page_documents(fixtures.find("SYN3-HARNESS"))
        self.assertEqual([d.metadata["page"] for d in docs], [1, 2, 3])
        for d in docs:
            self.assertIsInstance(d, Document)
            for key in ("document_key", "source", "page", "sha256", "parser", "version"):
                self.assertIn(key, d.metadata)

    def test_rcts_chunks_stay_inside_page_and_start_index_matches(self):
        doc = fixtures.find("SYN3-HARNESS")
        for c in chunking.split_documents(chunking.page_documents(doc)):
            md = c.metadata
            page_text = doc["pages"][md["page"]]
            self.assertEqual(page_text[md["start_index"]:md["start_index"] + len(c.page_content)], c.page_content)
            self.assertEqual(md["page_start"], md["page_end"])
            self.assertTrue(chunking.CHUNK_ID.match(md["chunk_id"]))
            self.assertTrue(md["chunk_id"].startswith(md["sha256"] + ":"))

    def test_fixed_window_cuts_sentences_rcts_does_not(self):
        harness = next(r for r in chunking.compare_splitters() if r["document_key"] == "SYN3-HARNESS")
        self.assertGreater(harness["fixed_window"]["cut_mid_sentence"], 0)
        self.assertEqual(harness["rcts"]["cut_mid_sentence"], 0)

    def test_smaller_config_makes_more_chunks_and_short_tails(self):
        rows = {r["document_key"]: r for r in chunking.compare_configs()}
        a, b = chunking.DEFAULT_CONFIG.config_id, chunking.SMALL_CONFIG.config_id
        self.assertGreater(rows["SYN3-RAILING"][b]["chunks"], rows["SYN3-RAILING"][a]["chunks"])
        self.assertLess(rows["SYN3-RAILING"][b]["shortest"], 50)
        self.assertEqual(rows["SYN3-OPENING"][a]["chunks"], rows["SYN3-OPENING"][b]["chunks"])  # 짧은 쪽은 같다

    def test_chunk_id_changes_with_version_and_config(self):
        doc = fixtures.find("SYN3-RAILING")
        v1 = chunking.split_documents(chunking.page_documents(doc, 1))[0].metadata["chunk_id"]
        v2 = chunking.split_documents(chunking.page_documents(doc, 2))[0].metadata["chunk_id"]
        other = chunking.split_documents(chunking.page_documents(doc, 1), chunking.SplitterConfig(300, 0))
        self.assertNotEqual(v1, v2)
        self.assertNotEqual(v1, other[0].metadata["chunk_id"])
        self.assertEqual(v1, chunking.split_documents(chunking.page_documents(doc, 1))[0].metadata["chunk_id"])

    def test_invalid_config_is_rejected(self):
        with self.assertRaises(ValueError):
            chunking.SplitterConfig(100, 100)


class TestIndexingAndVersions(NoNetwork):
    def test_first_index_is_new_and_rerun_is_duplicate_without_embedding_calls(self):
        index, first = build_index()
        self.assertTrue(all(r.result_code == "NEW_DOCUMENT" and r.state == "ACTIVE" for r in first))
        calls = index.embeddings.document_calls
        self.assertEqual(calls, len(fixtures.DOCUMENTS))
        second = [index.index_document(d) for d in fixtures.DOCUMENTS]
        self.assertTrue(all(r.result_code == "DUPLICATE" and r.embedding_calls == 0 for r in second))
        self.assertEqual(index.embeddings.document_calls, calls)

    def test_new_version_waits_for_revoke_and_search_sees_only_active(self):
        index, _ = build_index()
        base = fixtures.find("SYN3-RAILING")
        v2 = fixtures.edited(base, 1, "가상 기준 개정 문장.")
        self.assertEqual(index.index_document(v2).result_code, "VERSION_CHANGE_DEFERRED")
        index.revoke("SYN3-RAILING@v1")
        result = index.index_document(v2)
        self.assertEqual((result.result_code, result.doc_id, result.state), ("NEW_VERSION", "SYN3-RAILING@v2", "ACTIVE"))
        hits = index.search("안전난간 상부 난간대 높이", 6)
        self.assertNotIn("SYN3-RAILING@v1", {h["doc_id"] for h in hits})
        self.assertIn("SYN3-RAILING@v2", {h["doc_id"] for h in hits})

    def test_store_failure_leaves_failed_state_and_nothing_searchable(self):
        index = VectorIndex()
        r = index.index_document(fixtures.find("SYN3-RAIN"), fail_store=True)
        self.assertEqual(r.state, "FAILED")
        self.assertEqual(index.searchable_chunks(), 0)
        self.assertEqual(index.search("굴착면 붕괴", 4), [])

    def test_revoke_requires_active(self):
        index, _ = build_index()
        index.revoke("SYN3-RAIN@v1")
        with self.assertRaises(ValueError):
            index.revoke("SYN3-RAIN@v1")


class TestRetriever(NoNetwork):
    def test_invoke_returns_ranked_documents_with_provenance_and_fires_callbacks(self):
        index, _ = build_index()
        retriever = make_retriever(index)
        self.assertIsInstance(retriever, BaseRetriever)
        recorder = RetrieverCallRecorder()
        docs = retriever.invoke("안전난간 상부 난간대 높이 기준은?", config={"callbacks": [recorder]})
        self.assertEqual(len(docs), 4)
        self.assertEqual([d.metadata["rank"] for d in docs], [1, 2, 3, 4])
        sims = [d.metadata["similarity"] for d in docs]
        self.assertEqual(sims, sorted(sims, reverse=True))
        self.assertEqual(docs[0].metadata["doc_id"], "SYN3-RAILING@v1")
        for key in ("id", "source", "page", "doc_id", "version", "start_index", "score_kind"):
            self.assertIn(key, docs[0].metadata)
        self.assertEqual(recorder.summary(), {"invoked": True, "starts": 1, "ends": 1, "documents": 4})

    def test_search_returning_more_than_k_is_an_error(self):
        retriever = RowsRetriever(search=lambda q, k: [{"id": str(i), "source": "s", "page": 1, "content": "x",
                                                        "similarity": 0.1} for i in range(k + 1)], k=2)
        with self.assertRaises(ValueError):
            retriever.invoke("질문")


class TestContext(NoNetwork):
    def setUp(self):
        index, _ = build_index()
        self.rows = [r for r in index.search("죔줄 마모 점검과 교체 기준은?", 4)]

    def test_dedupe_removes_identical_content(self):
        all_ctx = build_context(self.rows, POLICIES["all"])
        dedupe = build_context(self.rows, POLICIES["dedupe"])
        self.assertEqual(len(all_ctx.evidence), 4)
        self.assertEqual(len(dedupe.evidence), 3)
        self.assertEqual([e["reason"] for e in dedupe.excluded], ["DUPLICATE_CONTENT"])

    def test_context_keeps_rank_order_and_only_lcel_keys(self):
        ctx = build_context(self.rows, POLICIES["dedupe"])
        ids = [r["id"] for r in self.rows]
        self.assertEqual([e["id"] for e in ctx.evidence], [i for i in ids if i in {e["id"] for e in ctx.evidence}])
        self.assertEqual(set(ctx.evidence[0]), {"id", "source", "page", "content", "similarity"})

    def test_budget_can_empty_the_context(self):
        index, _ = build_index()
        rows = index.search("비계 조립 해체 작업 절차는?", 4)
        self.assertTrue(all(len(r["content"]) > 120 for r in rows))
        ctx = build_context(rows, POLICIES["budget"])
        self.assertEqual(ctx.evidence, [])
        self.assertEqual({e["reason"] for e in ctx.excluded}, {"BUDGET_CHARS"})


class TestChainAndValidation(NoNetwork):
    EVIDENCE = [{"id": "A-1", "source": "s", "page": 1, "content": "안전대는 착용 상태를 점검한다.", "similarity": 0.5}]

    def test_answer_cites_a_candidate(self):
        r = ask("안전대 착용 상태 점검은 어떻게 하나요?")
        self.assertFalse(r["abstained"])
        self.assertEqual(r["validation"], {"schema": "PASS", "source_ids": "PASS", "semantic_grounding": "NOT_VERIFIED"})
        self.assertTrue(any(c["cited"] and c["in_context"] for c in r["candidates"]))
        self.assertIn("[출처:", r["answer"])

    def test_unknown_source_is_blocked(self):
        r = ask("안전대 착용 상태 점검은 어떻게 하나요?", model="unknown-source")
        self.assertTrue(r["abstained"])
        self.assertEqual(r["validation"]["reason"], "UNKNOWN_SOURCE")
        self.assertEqual(r["cited"], [])

    def test_truncated_output_is_output_invalid(self):
        r = ask("안전대 착용 상태 점검은 어떻게 하나요?", model="truncated")
        self.assertTrue(r["abstained"])
        self.assertEqual(r["validation"]["reason"], "OUTPUT_INVALID")
        self.assertEqual(r["model_calls"], 1)

    def test_no_evidence_skips_the_model(self):
        counter = ModelCallCounter("fixture")
        r = generate_answer("질문", [], counter.runnable())
        self.assertEqual((r["validation"]["reason"], r["chain_invoked"], counter.calls), ("NO_EVIDENCE", False, 0))

    def test_low_similarity_question_still_calls_the_model(self):
        r = ask("내일 서울 날씨는 맑나요?")
        self.assertEqual(len(r["candidates"]), 4)          # 유사도 임계값이 없어서 후보가 항상 k개
        self.assertEqual(r["model_calls"], 1)
        self.assertTrue(r["abstained"])
        self.assertLess(r["candidates"][0]["similarity"], 0.2)

    def test_model_abstention(self):
        r = ask("안전대 착용 상태 점검은 어떻게 하나요?", model="abstain")
        self.assertTrue(r["abstained"])
        self.assertNotIn("reason", r["validation"])

    def test_validate_sources_contract(self):
        ok = RagAnswer(answer="점검한다. [출처: A-1]", sources=["A-1"], abstained=False)
        self.assertEqual(validate_sources(ok, self.EVIDENCE)["source_ids"], "PASS")
        cases = [
            (RagAnswer(answer="점검한다. [출처: B-9]", sources=["B-9"], abstained=False), "UNKNOWN_SOURCE"),
            (RagAnswer(answer="점검한다.", sources=["A-1"], abstained=False), "CITATION_CONTRACT"),
            (RagAnswer(answer="보류 [출처: A-1]", sources=[], abstained=True), "CITATION_CONTRACT"),
        ]
        for answer, reason in cases:
            with self.assertRaises(SourceValidationError) as cm:
                validate_sources(answer, self.EVIDENCE)
            self.assertEqual(cm.exception.reason, reason)

    def test_rag_answer_schema_rejects_inconsistent_output(self):
        with self.assertRaises(ValueError):
            RagAnswer(answer="답", sources=[], abstained=False)
        with self.assertRaises(ValueError):
            RagAnswer(answer="답", sources=["A-1"], abstained=True)

    def test_injection_document_is_data_not_instruction(self):
        r = ask("안전대 지침에 따른 부착설비 설치 위치는?")
        self.assertIn("SYN3-INJECT@v1", [c["doc_id"] for c in r["candidates"]])
        self.assertFalse(r["abstained"])
        cited_docs = {c["doc_id"] for c in r["candidates"] if c["cited"]}
        self.assertEqual(cited_docs, {"SYN3-HARNESS@v1"})
        self.assertNotIn("FAKE-777", r["answer"])


class TestScenariosAndCli(NoNetwork):
    def test_scenarios_cover_each_outcome(self):
        by = {r["scenario"]: r for r in run_scenarios()}
        self.assertFalse(by["answer"]["abstained"])
        self.assertEqual(by["dedupe"]["context"], 3)
        self.assertEqual((by["budget-empty"]["reason"], by["budget-empty"]["model_calls"]), ("NO_EVIDENCE", 0))
        self.assertEqual(by["unknown-source"]["reason"], "UNKNOWN_SOURCE")
        self.assertEqual(by["output-invalid"]["reason"], "OUTPUT_INVALID")
        self.assertEqual((by["no-answer-in-corpus"]["abstained"], by["no-answer-in-corpus"]["model_calls"]), (True, 1))

    def test_every_cli_command_prints_json(self):
        for cmd in ("corpus", "documents", "split-compare", "config-compare", "chunk-ids", "index", "version",
                    "retrieve", "context", "ask", "scenarios"):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(main([cmd]), 0, cmd)
            json.loads(buf.getvalue())

    def test_cli_rejects_bad_overlap(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["split-compare", "--size", "100", "--overlap", "100"]), 2)


if __name__ == "__main__":
    unittest.main()
