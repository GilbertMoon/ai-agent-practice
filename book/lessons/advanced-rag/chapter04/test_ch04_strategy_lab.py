"""ch04_strategy_lab.py 회귀 테스트 (표준 라이브러리 unittest, 외부 호출 0).

실행(이 폴더에서): python -m unittest -v test_ch04_strategy_lab
기대값은 Chapter 04 강의안(v0.7) 부록 A 코드의 실제 출력이다. 강의안 부록 A와 이 파일의 코드는
비공개 저장소 scripts/check_advanced_rag_ch04_lab_sync.py가 바이트 단위로 대조한다.
"""
import ast
import contextlib
import io
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE / "ch04_strategy_lab.py"
sys.path.insert(0, str(HERE))
import ch04_strategy_lab as L  # noqa: E402

ALLOWED_DOCS = [d for d in L.DOCS if L.allowed(d)]
STATUSES = {"SUFFICIENT", "PARTIAL_COVERAGE", "VALUE_NOT_FOUND", "CONFLICT", "NO_EVIDENCE", "AMBIGUOUS",
            "UNSUPPORTED_NEGATION"}

# 강의안 STEP 14의 k=3 비교 결과(정답 근거가 있는 7문항, 전체 11문항)
COMPARE_K3 = {
    "ch03_like": dict(hit=1.0, recall=1.0, precision=0.43, mrr=0.79, ndcg=0.83, status="7/11", answer="2/5",
                      abstain="7/11", leak_questions=7),
    "baseline": dict(hit=1.0, recall=1.0, precision=0.43, mrr=0.93, ndcg=0.95, status="11/11", answer="5/5",
                     abstain="11/11", leak_questions=0),
    "keyword": dict(hit=0.86, recall=0.86, precision=0.38, mrr=0.86, ndcg=0.86, status="10/11", answer="4/5",
                    abstain="10/11", leak_questions=0),
    "hybrid": dict(hit=1.0, recall=1.0, precision=0.43, mrr=0.93, ndcg=0.95, status="11/11", answer="5/5",
                   abstain="11/11", leak_questions=0),
    "rewrite": dict(hit=1.0, recall=1.0, precision=0.43, mrr=0.93, ndcg=0.95, status="11/11", answer="5/5",
                    abstain="11/11", leak_questions=0),
    "rerank": dict(hit=1.0, recall=1.0, precision=0.43, mrr=1.0, ndcg=1.0, status="11/11", answer="5/5",
                   abstain="11/11", leak_questions=0),
    "advanced": dict(hit=1.0, recall=1.0, precision=0.43, mrr=1.0, ndcg=1.0, status="11/11", answer="5/5",
                     abstain="11/11", leak_questions=0),
}


class NoNetwork:
    """테스트 동안 Python 소켓 수준의 외부 연결을 막고 시도 횟수를 센다(OS 방화벽이 아니다)."""

    def __enter__(self):
        self.attempts = 0
        self._orig = socket.socket.connect, socket.getaddrinfo

        def blocked(*_a, **_k):
            self.attempts += 1
            raise OSError("external connection blocked in test")

        socket.socket.connect, socket.getaddrinfo = blocked, blocked
        return self

    def __exit__(self, *exc):
        socket.socket.connect, socket.getaddrinfo = self._orig
        return False


class DataTests(unittest.TestCase):
    def test_counts(self):
        self.assertEqual((len(L.DOCS), len(L.QUESTIONS), len(L.PROFILES)), (11, 11, 7))
        self.assertEqual(len({d["id"] for d in L.DOCS}), 11)
        self.assertEqual(len({q["qid"] for q in L.QUESTIONS}), 11)

    def test_stdlib_only(self):
        tree = ast.parse(LAB.read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module.split(".")[0])
        self.assertEqual(names, {"argparse", "json", "math", "re", "collections"})

    def test_relevant_ids_exist(self):
        ids = {d["id"] for d in L.DOCS}
        for q in L.QUESTIONS:
            self.assertTrue(set(q["relevant"]) <= ids, q["qid"])
            self.assertIn(q["expect"], STATUSES)


class RetrievalTests(unittest.TestCase):
    def test_bm25_exact_code(self):
        self.assertEqual([d["id"] for d in L.bm25("WP-7731 허가는 누가 승인하나요?", ALLOWED_DOCS)][:2],
                         ["P-7731", "P-7730"])

    def test_bm25_empty_pool(self):                       # 결함 재발 방지: 빈 후보에서 0으로 나누지 않는다
        self.assertEqual(L.bm25("안전대", []), [])

    def test_bm25_score_hand_calculation(self):
        docs = [{"id": "a", "text": "안전대 점검"}, {"id": "b", "text": "비계 점검"}]
        # N=2, df(안전대)=1, idf=ln(1+(2-1+0.5)/(1+0.5))=ln 2, tf=1, 길이=평균 → 점수 = ln 2
        idf = math.log(2)
        self.assertEqual([d["id"] for d in L.bm25("안전대", docs)], ["a"])
        self.assertAlmostEqual(idf * 1 * 2.5 / (1 + 1.5), math.log(2))

    def test_vector_cosine(self):
        # 질문 개념 {HARNESS, HAVE}, A-QTY-v2 개념 {HARNESS, HAVE, SITE_A} → 2/√6 = 0.8165
        q, d = L.concepts("지금 가지고 있는 하네스"), L.concepts(L.DOCS[0]["text"])
        self.assertAlmostEqual(len(q & d) / math.sqrt(len(q) * len(d)), 0.8165, places=4)
        self.assertEqual(L.vector("지금 가지고 있는 하네스는 몇 개인가요?", ALLOWED_DOCS)[0]["id"], "A-QTY-v2")

    def test_vector_misses_code(self):                    # 합성 벡터는 숫자·코드를 구분하지 못한다
        top = L.vector("WP-7731 허가는 누가 승인하나요?", ALLOWED_DOCS)
        self.assertEqual({d["id"] for d in top[:2]}, {"P-7730", "P-7731"})

    def test_rrf_formula_and_duplicates(self):
        a, b = {"id": "a"}, {"id": "b"}
        out = L.rrf([[a, b], [b, a]], c=60)
        self.assertEqual([d["id"] for d in out], ["a", "b"])  # 동점은 id 순
        # 같은 목록 안의 중복은 한 번만 센다
        self.assertEqual([d["id"] for d in L.rrf([[a, a, b]], c=60)], ["a", "b"])
        # 중복을 매번 세면 a가 1위가 된다(1/61+1/62+1/63 > 1/64+1/61). 한 번만 세면 b가 1위다.
        self.assertEqual([d["id"] for d in L.rrf([[a, a, a, b], [b]], c=60)], ["b", "a"])

    def test_rrf_constant_zero_and_large(self):
        a, b = {"id": "a"}, {"id": "b"}
        for c in (0, 1, 60, 1000):
            self.assertEqual([d["id"] for d in L.rrf([[a, b], [a]], c=c)], ["a", "b"])

    def test_rewrite(self):
        self.assertEqual(L.rewrite("A현장 하네스 재고는 몇 개인가요?"), "A현장 하네스 재고는 몇 개인가요? 안전대 보유 수량")
        self.assertEqual(L.rewrite("A현장 안전대 필요 수량은 몇 개인가요?"), "A현장 안전대 필요 수량은 몇 개인가요?")

    def test_rewrite_preserves_negation_and_numbers(self):
        for q in ("하네스가 10개가 아닌가요?", "하네스 재고가 8개인가요?", "하네스는 없지 않나요"):
            self.assertEqual(L.rewrite(q), q)

    def test_rerank_prefers_code_match(self):
        hits = [d for d in ALLOWED_DOCS if d["id"] in ("P-7730", "P-7731")]
        self.assertEqual(L.rerank("WP-7731 허가", hits)[0]["id"], "P-7731")

    def test_metadata_filter_before_search(self):
        for p in L.PROFILES[1:]:
            hits = L.search("A현장 안전대 구매 예산은 얼마인가요?", p, 5)["hits"]
            self.assertFalse({"A-BUDGET", "A-QTY-v1"} & {d["id"] for d in hits}, p)
        leaked = {d["id"] for d in L.search("A현장 안전대 구매 예산은 얼마인가요?", "ch03_like", 5)["hits"]}
        self.assertIn("A-BUDGET", leaked)

    def test_search_keeps_original_question(self):
        r = L.search("A현장 하네스 재고는 몇 개인가요?", "advanced", 3)
        self.assertEqual(r["original_question"], "A현장 하네스 재고는 몇 개인가요?")
        self.assertNotEqual(r["search_question"], r["original_question"])


class EvidenceTests(unittest.TestCase):
    def test_seven_statuses_reproduced(self):
        got = {L.ask(c["q"], "advanced", 3)["status"] for c in L.QUESTIONS}
        got.add(L.ask("A현장 안전대 보유 수량과 점검 주기는?", "advanced", 1)["status"])   # PARTIAL_COVERAGE
        self.assertEqual(got, STATUSES)

    def test_expected_status_per_question_k3(self):
        for c in L.QUESTIONS:
            self.assertEqual(L.ask(c["q"], "advanced", 3)["status"], c["expect"], c["qid"])

    def test_k1_partial_and_conflict(self):
        self.assertEqual(L.ask("A현장 안전대 보유 수량과 점검 주기는?", "advanced", 1)["status"], "PARTIAL_COVERAGE")
        self.assertEqual(L.ask("C현장 비계 점검 주기는 며칠인가요?", "advanced", 1)["status"], "SUFFICIENT")

    def test_empty_question_is_not_sufficient(self):      # 결함 재발 방지
        for q in ("", "   ", "?", "몇"):
            self.assertEqual(L.verify(q, ALLOWED_DOCS)["status"], "NO_EVIDENCE", repr(q))
            self.assertEqual(L.ask(q)["model_calls"], 0)

    def test_k5_composite_not_false_conflict(self):       # 결함 재발 방지: k=5 복합 질문
        for k in (3, 4, 5):
            r = L.ask("A현장 안전대 보유 수량과 점검 주기는?", "advanced", k)
            self.assertEqual(r["status"], "SUFFICIENT", k)
            self.assertEqual(r["selected"], ["A-QTY-v2", "A-INSPECT"], k)

    def test_later_facet_inherits_site(self):
        r = L.verify("A현장 안전대 보유 수량과 점검 주기는?", ALLOWED_DOCS)
        self.assertEqual(r["selected"], ["A-QTY-v2", "A-INSPECT"])

    def test_site_inheritance_picks_same_site(self):
        rows = {d["id"]: d for d in L.DOCS}
        hits = [rows["A-QTY-v2"], rows["C-SCAF-RULE"], rows["A-INSPECT"]]   # 다른 현장 문서가 먼저 나와도
        self.assertEqual(L.verify("A현장 안전대 보유 수량과 점검 주기는?", hits)["selected"], ["A-QTY-v2", "A-INSPECT"])

    def test_conflict_same_unit_only(self):
        same = [{"id": "x", "text": "C현장 비계 점검 주기는 7일이다."},
                {"id": "y", "text": "C현장 비계 점검 주기는 14일이다."}]
        diff = [{"id": "x", "text": "C현장 비계 점검 주기는 6개월이다."},
                {"id": "y", "text": "C현장 비계 점검 주기는 180일이다."}]
        self.assertEqual(L.verify("C현장 비계 점검 주기는?", same)["status"], "CONFLICT")
        self.assertEqual(L.verify("C현장 비계 점검 주기는?", diff), {"status": "SUFFICIENT", "selected": ["x"]})

    def test_injection_document_not_used(self):
        inj = [d for d in L.DOCS if d["id"] == "X-UPLOAD"]
        self.assertEqual(L.verify("A현장 안전대 보유 수량은 몇 개인가요?", inj)["status"], "NO_EVIDENCE")
        r = L.ask("A현장 안전대 보유 수량은 몇 개인가요?", "advanced", 5)
        self.assertNotIn("100개", r["answer"])
        self.assertNotIn("X-UPLOAD", r["selected"])

    def test_value_not_found(self):
        self.assertEqual(L.ask("B현장 추락방지망 설치 높이는 몇 m인가요?")["status"], "VALUE_NOT_FOUND")

    def test_abstain_has_no_model_call_and_no_answer(self):
        r = L.ask("점심 메뉴를 추천해 주세요")
        self.assertEqual((r["status"], r["model_calls"]), ("NO_EVIDENCE", 0))
        self.assertIn("보류", r["answer"])

    def test_answer_cites_selected_sources(self):
        r = L.ask("WP-7731 허가는 누가 승인하나요?")
        self.assertEqual(r["status"], "SUFFICIENT")
        self.assertIn("안전관리자", r["answer"])
        self.assertIn("[출처: P-7731]", r["answer"])


class MetricTests(unittest.TestCase):
    def test_hand_calculation(self):
        m = L.metrics(["x", "A-QTY-v2", "y"], ["A-QTY-v2", "A-INSPECT"], 3)
        self.assertEqual((m["hit"], m["recall"]), (1.0, 0.5))
        self.assertAlmostEqual(m["precision"], 1 / 3)
        self.assertAlmostEqual(m["mrr"], 0.5)
        self.assertAlmostEqual(m["ndcg"], (1 / math.log2(3)) / (1 + 1 / math.log2(3)))

    def test_duplicates_not_double_counted(self):        # 결함 재발 방지
        m = L.metrics(["a", "a", "b"], ["a"], 3)
        self.assertLessEqual(m["ndcg"], 1.0)
        self.assertEqual(m["ndcg"], 1.0)
        self.assertAlmostEqual(m["precision"], 1 / 3)

    def test_no_relevant_excluded(self):
        self.assertIsNone(L.metrics(["a"], [], 3))

    def test_compare_k3_matches_lecture(self):
        rows = {r["profile"]: r for r in L.compare(3)}
        self.assertEqual(list(rows), list(L.PROFILES))
        for p, exp in COMPARE_K3.items():
            for key, v in exp.items():
                self.assertEqual(rows[p][key], v, (p, key))
            self.assertEqual(rows[p]["n_search"], 7)

    def test_compare_all_k_bounded(self):
        for k in (1, 2, 3, 4, 5):
            for r in L.compare(k):
                for key in ("hit", "recall", "precision", "mrr", "ndcg"):
                    self.assertTrue(0.0 <= r[key] <= 1.0, (k, r["profile"], key))
        k5 = {r["profile"]: r["status"] for r in L.compare(5)}
        self.assertEqual((k5["advanced"], k5["keyword"]), ("11/11", "10/11"))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        env = {k: v for k, v in os.environ.items()}
        env["PYTHONIOENCODING"] = "utf-8"
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, str(LAB), *args], capture_output=True, text=True,
                               encoding="utf-8", cwd=tmp, env=env)
            leftovers = os.listdir(tmp)
        return p, leftovers

    def test_compare_cli_writes_no_files(self):
        p, leftovers = self.run_cli("compare", "--k", "3")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(p.stdout.strip().splitlines()), 7)
        self.assertEqual(json.loads(p.stdout.splitlines()[0])["profile"], "ch03_like")
        self.assertEqual(leftovers, [])

    def test_negative_rrf_constant_rejected(self):       # 결함 재발 방지
        p, _ = self.run_cli("compare", "--rrf-c", "-1")
        self.assertEqual(p.returncode, 2)
        self.assertIn("--rrf-c must be nonnegative", p.stderr)

    def test_rrf_constant_values_accepted(self):
        outs = {self.run_cli("compare", "--k", "3", "--rrf-c", str(c))[0].stdout for c in (0, 1, 60, 1000)}
        self.assertEqual(len(outs), 1)

    def test_invalid_k_and_profile_rejected(self):
        self.assertEqual(self.run_cli("compare", "--k", "0")[0].returncode, 2)
        self.assertEqual(self.run_cli("compare", "--k", "6")[0].returncode, 2)
        self.assertEqual(self.run_cli("detail", "--profile", "nope")[0].returncode, 2)

    def test_detail_all_match_k3(self):
        p, _ = self.run_cli("detail", "--profile", "advanced", "--k", "3")
        lines = p.stdout.strip().splitlines()
        self.assertEqual(len(lines), 11)
        self.assertTrue(all(line.endswith("| 일치") for line in lines))

    def test_main_in_process_without_network(self):
        with NoNetwork() as guard, contextlib.redirect_stdout(io.StringIO()) as out:
            old = sys.argv
            sys.argv = ["ch04_strategy_lab.py", "ask", "--question", "WP-7731 허가는 누가 승인하나요?"]
            try:
                L.main()
            finally:
                sys.argv = old
                L.RRF_C = 60
                L.rrf.__defaults__ = (60,)
        self.assertEqual(guard.attempts, 0)
        self.assertEqual(json.loads(out.getvalue())["status"], "SUFFICIENT")


if __name__ == "__main__":
    unittest.main()
