"""ch05_graph_lab.py 회귀 테스트 (unittest, 외부 호출 0).

실행(이 폴더에서): python -m unittest -v test_ch05_graph_lab
기대값은 Chapter 05 강의안(v0.7) 부록 A 코드의 실제 출력이다. ch05_graph_lab.py는 강의안 부록 A와 같은 코드다.
"""
import ast
import contextlib
import io
import json
import operator
import socket
import sys
import unittest
from pathlib import Path
from typing import get_type_hints
from unittest import mock

HERE = Path(__file__).resolve().parent
LAB = HERE / "ch05_graph_lab.py"
sys.path.insert(0, str(HERE))
import ch05_graph_lab as L  # noqa: E402

HARNESS = "A동 안전대 보유 수량"


def cli(*args):
    """main()을 같은 프로세스에서 부른다. 반환: (종료 코드, 표준 출력, 표준 오류)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = L.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class NoNetworkCase(unittest.TestCase):
    """Python 소켓 수준에서 외부 연결을 막고, 시도가 한 번이라도 있으면 실패한다(OS 방화벽이 아니다)."""

    def setUp(self):
        self.assertEqual(L.MUTANT, set())
        blocked = mock.Mock(side_effect=OSError("external connection blocked in test"))
        for target in ("connect", "connect_ex"):
            p = mock.patch.object(socket.socket, target, blocked)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(socket, "getaddrinfo", blocked)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: self.assertEqual(blocked.call_count, 0, "외부 연결 시도"))
        self.addCleanup(L.MUTANT.clear)


class SourceTests(NoNetworkCase):
    def test_only_stdlib_and_langgraph(self):
        names = set()
        for node in ast.walk(ast.parse(LAB.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module.split(".")[0])
        self.assertEqual(names - set(sys.stdlib_module_names), {"langgraph"})


class StateTests(NoNetworkCase):
    def test_only_trace_has_reducer(self):
        for cls in (L.QueryState, L.IndexState):
            hints = get_type_hints(cls, include_extras=True)
            with_reducer = {k: v.__metadata__ for k, v in hints.items() if hasattr(v, "__metadata__")}
            self.assertEqual(with_reducer, {"trace": (operator.add,)}, cls.__name__)

    def test_internal_fields_stay_out_of_output(self):
        state, out = L.run_graph_state(HARNESS), L.run_graph(HARNESS)
        self.assertEqual(set(state) - set(out), {"draft", "fault", "k", "question", "selected"})
        self.assertEqual(set(out), set(L.OUTPUT_KEYS) | {"trace"})

    def test_input_fields_are_not_changed(self):
        state = L.run_graph_state(HARNESS, 2, "citation")
        self.assertEqual((state["question"], state["k"], state["fault"]), (HARNESS, 2, "citation"))

    def test_requests_do_not_share_trace(self):
        for _ in range(3):
            self.assertEqual(len(L.run_graph(HARNESS)["trace"]), 3)

    def test_reducer_demo(self):
        code, out, _ = cli("reducer")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"with_reducer": {"value": "B", "events": ["A", "B"]},
                                           "no_reducer": {"value": "B", "events": ["B"]}})


class GraphShapeTests(NoNetworkCase):
    def edges(self, graph):
        g = graph.get_graph()
        self.assertFalse(any(e.conditional for e in g.edges), "Chapter 05에는 조건부 Edge가 없다")
        return [(e.source, e.target) for e in g.edges]

    def test_query_graph_is_fixed_line(self):
        names = ["__start__", "retrieve", "generate", "validate", "__end__"]
        self.assertEqual(sorted(self.edges(L.QUERY_GRAPH)), sorted(zip(names, names[1:])))

    def test_indexing_graph_is_fixed_line(self):
        names = ["__start__", "check_file", "load", "split", "embed", "store", "verify", "__end__"]
        self.assertEqual(sorted(self.edges(L.make_index_graph({}))), sorted(zip(names, names[1:])))

    def test_no_conditional_edges_are_registered(self):
        for graph in (L.QUERY_GRAPH, L.make_index_graph({})):
            self.assertEqual({k: v for k, v in graph.builder.branches.items() if v}, {})

    def test_registered_edges_are_exact(self):
        """그림은 END로 가는 군더더기 Edge를 생략하므로 등록된 Edge도 직접 확인한다."""
        names = ["__start__", "retrieve", "generate", "validate", "__end__"]
        self.assertEqual(L.QUERY_GRAPH.builder.edges, set(zip(names, names[1:])))

    def test_no_checkpointer(self):
        self.assertIsNone(L.QUERY_GRAPH.checkpointer)


class QueryTests(NoNetworkCase):
    def test_expected_evidence_answer_and_citation(self):
        for qid, question, evidence, answer, sources in L.QUESTIONS:
            with self.subTest(qid):
                r = L.run_graph(question)
                self.assertEqual((r["evidence_status"], r["sources"]), (evidence, sources))
                self.assertEqual(r["answer"], answer or L.ABSTAIN)
                self.assertEqual(r["status"], "COMPLETED" if answer else "ABSTAINED")
                self.assertEqual(r["model_calls"], 1 if answer else 0)

    def test_sources_come_from_hits(self):
        for _, question, *_ in L.QUESTIONS:
            for k in (1, 2, 3):
                r = L.run_graph(question, k)
                self.assertLessEqual(len(r["hits"]), k)
                self.assertLessEqual(set(r["sources"]), set(r["hits"]))

    def test_old_version_is_filtered_before_search(self):
        self.assertNotIn("LADDER-00", L.run_graph("A동 사다리 점검 주기")["hits"])

    def test_direct_and_graph_are_equal(self):
        rows = L.compare_rows()
        self.assertEqual((len(rows), [r for r in rows if not r["equal"]]), (18, []))
        for _, question, *_ in L.QUESTIONS:               # compare_rows()의 판정을 믿지 않고 직접 비교한다
            for k in (1, 2, 3):
                direct, graph = L.run_direct(question, k), L.run_graph(question, k)
                self.assertEqual({key: direct[key] for key in L.OUTPUT_KEYS}, {key: graph[key] for key in L.OUTPUT_KEYS})

    def test_compare_reports_a_difference(self):
        real = L.run_direct
        with mock.patch.object(L, "run_direct", lambda q, k=3, fault="none": {**real(q, k, fault), "answer": "다른 답"}):
            rows = L.compare_rows()
        self.assertEqual({(r["equal"], tuple(r["diff"])) for r in rows}, {(False, ("answer",))})

    def test_stream_order(self):
        chunks = L.QUERY_GRAPH.stream(L.initial(HARNESS), stream_mode="updates")
        self.assertEqual([name for c in chunks for name in c], ["retrieve", "generate", "validate"])


class FailureTests(NoNetworkCase):
    def test_retrieve_and_generate_errors_skip_the_rest(self):
        cases = {"retrieve": ("RETRIEVE_FAILED", 0, ["retrieve:ERROR", "generate:SKIPPED", "validate:SKIPPED"]),
                 "generate": ("GENERATE_FAILED", 1, ["retrieve:OK", "generate:ERROR", "validate:SKIPPED"])}
        for fault, (code, calls, trace) in cases.items():
            with self.subTest(fault):
                r = L.run_graph(HARNESS, fault=fault)
                self.assertEqual((r["status"], r["code"], r["model_calls"], r["trace"]), ("ERROR", code, calls, trace))
                self.assertEqual((r["sources"], r["abstained"]), ([], True))

    def test_skipped_node_updates_trace_only(self):
        chunks = list(L.QUERY_GRAPH.stream(L.initial(HARNESS, fault="retrieve"), stream_mode="updates"))
        self.assertEqual([sorted(c["generate"]) for c in chunks if "generate" in c], [["trace"]])

    def test_unexpected_exception_becomes_error_state(self):
        with mock.patch.object(L, "check_evidence", side_effect=KeyError("boom")):
            r = L.run_graph(HARNESS)
        self.assertEqual((r["status"], r["code"]), ("ERROR", "KeyError"))
        self.assertEqual(r["trace"][-1], "validate:SKIPPED")

    def test_direct_run_raises_but_graph_records(self):
        with self.assertRaises(L.InjectedFault):
            L.run_direct(HARNESS, fault="retrieve")
        self.assertEqual(L.run_graph(HARNESS, fault="retrieve")["status"], "ERROR")


class CitationGuardTests(NoNetworkCase):
    def test_fake_citation_is_rejected(self):
        r = L.run_graph(HARNESS, fault="citation")
        self.assertEqual((r["status"], r["code"], r["sources"], r["answer"]),
                         ("ABSTAINED", "CITATION_NOT_ALLOWED", [], L.REJECT))
        self.assertEqual(r["trace"][-1], "validate:REJECTED")

    def test_guard_rules(self):
        draft = {"answer": "8개", "sources": ["FALL-01"], "abstained": False}
        self.assertEqual(L.citation_guard(draft, ["FALL-01"]), ("OK", None))
        self.assertEqual(L.citation_guard({**draft, "sources": []}, ["FALL-01"])[1], "CITATION_NOT_ALLOWED")
        self.assertEqual(L.citation_guard({**draft, "answer": "9개"}, ["FALL-01"])[1], "VALUE_NOT_IN_SOURCE")


class IndexTests(NoNetworkCase):
    def test_all_index_cases(self):
        cases = {"none": ("ACTIVE", None, 3, True), "duplicate": ("SKIPPED", "DUPLICATE", 3, True),
                 "parse": ("ERROR", "ValueError", 0, False), "embed": ("ERROR", "TimeoutError", 0, False),
                 "verify": ("FAILED", "VERIFY_FAILED", 3, False)}
        self.assertEqual(set(cases), set(L.INDEX_FAULTS))
        for fault, expected in cases.items():
            with self.subTest(fault):
                r = L.run_index(fault)
                self.assertEqual((r["status"], r["code"], r["stored_rows"], r["active"]), expected)
                self.assertEqual(len(r["trace"]), 6)

    def test_second_run_on_same_store_is_duplicate(self):
        store = {}
        self.assertEqual(L.run_index(store=store)["status"], "ACTIVE")
        r = L.run_index(store=store)
        self.assertEqual((r["status"], r["stored_rows"]), ("SKIPPED", 3))
        self.assertEqual(r["trace"], ["check_file:REJECTED"] + [n + ":SKIPPED" for n in
                                                                  ("load", "split", "embed", "store", "verify")])


class MatrixAndMutationTests(NoNetworkCase):
    def test_matrix_all_pass(self):
        rows = L.matrix_rows()
        self.assertEqual(len(rows), 14)
        self.assertEqual([r for r in rows if r["result"] != "PASS"], [])

    def test_matrix_reports_failure_with_exit_code_1(self):
        bad = [("X1", "query", (HARNESS, 3, "none"), {"answer": "999개"})]
        with mock.patch.object(L, "MATRIX", bad):
            code, out, _ = cli("matrix")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.splitlines()[0])["diff"], ["answer"])

    def test_mutation_result_matches_lecture(self):
        rows = L.mutate()
        self.assertEqual([r["mutant"] for r in rows if r["result"] == "SURVIVED"], ["tie_order"])
        self.assertEqual(len(rows), 7)
        self.assertEqual(L.MUTANT, set())

    def test_crash_counts_as_killed(self):
        with mock.patch.object(L, "matrix_rows", side_effect=KeyError("boom")):
            rows = L.mutate()
        self.assertEqual({(r["result"], *r["failed_rows"]) for r in rows}, {("KILLED", "crash:KeyError")})
        self.assertEqual(L.MUTANT, set())


class CliTests(NoNetworkCase):
    def test_every_command_exits_zero(self):
        for args in (["state"], ["reducer"], ["diagram"], ["diagram", "--graph", "indexing"], ["ask"], ["stream"],
                     ["compare", "--repeat", "1"], ["compare", "--fault", "retrieve"], ["index"], ["matrix"],
                     ["mutate"]):
            with self.subTest(args):
                code, out, _ = cli(*args)
                self.assertEqual(code, 0)
                self.assertTrue(out.strip())

    def test_stream_shows_key_names_only(self):
        self.assertEqual(json.loads(cli("stream", "--fault", "retrieve")[1]),
                         [{"retrieve": ["abstained", "answer", "code", "sources", "status", "trace"]},
                          {"generate": ["trace"]}, {"validate": ["trace"]}])

    def test_compare_fault_matches_lecture(self):
        cases = {"retrieve": ("exception InjectedFault: RETRIEVE_FAILED", "ERROR", "RETRIEVE_FAILED"),
                 "generate": ("exception InjectedFault: GENERATE_FAILED", "ERROR", "GENERATE_FAILED"),
                 "citation": ("returned ABSTAINED code=CITATION_NOT_ALLOWED", "ABSTAINED", "CITATION_NOT_ALLOWED")}
        for fault, expected in cases.items():
            with self.subTest(fault):
                r = json.loads(cli("compare", "--fault", fault)[1])
                self.assertEqual((r["direct"], r["graph_status"], r["graph_code"]), expected)

    def test_invalid_input_exits_two(self):
        for args in (["ask", "--question", " "], ["ask", "--question", "가" * 201], ["ask", "--k", "9"],
                     ["ask", "--fault", "unknown"], ["index", "--fault", "unknown"], ["compare", "--repeat", "0"],
                     ["compare", "--repeat", "201"], ["unknown"]):
            with self.subTest(args):
                self.assertEqual(cli(*args)[0], 2)


if __name__ == "__main__":
    unittest.main()
