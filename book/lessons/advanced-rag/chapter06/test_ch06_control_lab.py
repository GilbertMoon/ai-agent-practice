"""ch06_control_lab.py 단위 시험. 외부 연결이 있으면 실패한다."""
import io
import json
import socket
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import ch06_control_lab as lab

OK_Q, OTHER_Q, NO_VALUE_Q, NO_DOC_Q, VAGUE_Q, ODD_Q = lab.QUESTIONS


def cli(*args):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = lab.main(list(args))
    return code, out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        lab.MUTANT.clear()
        patcher = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("external connection"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lab.MUTANT.clear)


class Routing(Base):
    def paths(self, question, fault="none"):
        return lab.visited(lab.run_query(question, fault)["trace"])

    def test_only_needed_nodes_are_visited(self):
        self.assertEqual(self.paths(OK_Q), ["open_turn", "retrieve", "generate", "validate", "close_turn"])
        for question in (NO_VALUE_Q, NO_DOC_Q, VAGUE_Q):
            self.assertEqual(self.paths(question), ["open_turn", "retrieve", "abstain", "close_turn"])
        self.assertEqual(self.paths(ODD_Q), ["open_turn", "abstain", "close_turn"])
        self.assertEqual(self.paths(OK_Q, "retrieve"), ["open_turn", "retrieve", "close_turn"])
        self.assertEqual(self.paths(OK_Q, "generate"), ["open_turn", "retrieve", "generate", "close_turn"])

    def test_error_is_not_turned_into_abstain(self):
        out = lab.run_query(OK_Q, "retrieve")
        self.assertEqual((out["status"], out["code"], out["model_calls"]), ("ERROR", "RETRIEVE_FAILED", 0))

    def test_unexpected_error_hides_its_message(self):
        with mock.patch.object(lab, "search", side_effect=RuntimeError("내부 경로")):
            out = lab.run_query(OK_Q)
        self.assertEqual((out["status"], out["code"], out["answer"]), ("ERROR", "RuntimeError", lab.ERROR_ANSWER))
        self.assertNotIn("내부 경로", json.dumps(out, ensure_ascii=False))

    def test_citation_must_be_selected_not_just_found(self):
        out = lab.validate({"hits": ["FALL-01", "FALL-02"], "selected": ["FALL-01"], "draft": {"answer": "10개", "sources": ["FALL-02"]}})
        self.assertEqual((out["status"], out["code"], out["sources"]), ("ABSTAINED", "CITATION_NOT_ALLOWED", []))

    def test_evidence_states(self):
        got = [lab.run_query(q)["code"] for q in (NO_VALUE_Q, NO_DOC_Q, VAGUE_Q, ODD_Q)]
        self.assertEqual(got, ["VALUE_NOT_FOUND", "NO_EVIDENCE", "AMBIGUOUS", "OUT_OF_SCOPE"])

    def test_scope_rule_needs_the_whole_sentence(self):
        self.assertEqual(lab.run_query("오늘 날씨 어때 A동 안전대 보유 수량")["code"], "NO_EVIDENCE")

    def test_fixed_graph_gives_same_result_with_more_nodes(self):
        rows = lab.compare_rows()
        self.assertEqual([(r["question"], r["diff"]) for r in rows if r["diff"]], [(ODD_Q, ["evidence_status"])])
        self.assertTrue(all(r["fixed_nodes"] == 6 > r["conditional_nodes"] for r in rows))

    def test_registered_edges(self):
        g = lab.build_query_graph().get_graph()
        edges = {(e.source, e.target, e.conditional) for e in g.edges}
        self.assertEqual(edges, {
            ("__start__", "open_turn", False), ("open_turn", "retrieve", True), ("open_turn", "abstain", True),
            ("retrieve", "generate", True), ("retrieve", "abstain", True), ("retrieve", "close_turn", True),
            ("generate", "validate", True), ("generate", "close_turn", True), ("abstain", "close_turn", False),
            ("validate", "close_turn", False), ("close_turn", "__end__", False)})

    def test_fixed_edge_does_not_cancel_command(self):
        self.assertEqual(lab.command_demo(), {"command_only": ["decide", "left"],
                                              "command_plus_fixed_edge": ["decide", "left", "right"]})

    def test_input_is_checked_before_the_graph(self):
        for question, fault in (("", "none"), ("  ", "none"), ("가" * 201, "none"), (OK_Q, "typo")):
            with self.assertRaises(ValueError):
                lab.run_query(question, fault)


class Turns(Base):
    def test_second_turn_equals_single_run(self):
        for first_fault in lab.FAULTS:
            for question in lab.QUESTIONS:
                second = lab.chat_demo([OK_Q, question], first_fault)["turns"][1]
                self.assertEqual(second, lab.run_query(question), (first_fault, question))

    def test_history_is_kept(self):
        out = lab.chat_demo([OK_Q, ODD_Q, OTHER_Q])
        self.assertEqual(out["source_history"], ["FALL-01", "LADDER-01"])
        self.assertEqual([x.split(" → ")[1] for x in out["turn_history"]], ["COMPLETED", "ABSTAINED", "COMPLETED"])
        first_failed = lab.chat_demo([OK_Q, OTHER_Q], "retrieve")
        self.assertEqual([x.split(" → ")[1] for x in first_failed["turn_history"]], ["ERROR", "COMPLETED"])

    def test_no_reset_mixes_turns(self):
        lab.MUTANT.add("no_reset")
        second = lab.chat_demo([OK_Q, ODD_Q])["turns"][1]
        self.assertEqual((second["evidence_status"], second["model_calls"], len(second["trace"])), ("SUFFICIENT", 1, 8))


class ThreadAccess(Base):
    def test_unknown_and_foreign_threads_look_the_same(self):
        out = lab.thread_demo()
        self.assertEqual(out["lee_opens_t-1"], "PermissionError: THREAD_ACCESS_DENIED")
        self.assertEqual(out["lee_opens_t-1"], out["lee_opens_unknown"])
        self.assertEqual((out["kim"], out["lee"]), ([OK_Q], [OTHER_Q]))

    def test_every_chat_entry_checks_owner(self):
        chat = lab.ChatSessions()
        chat.open("kim", "t-1")
        for call in (lambda: chat.ask("lee", "t-1", OK_Q), lambda: chat.state("lee", "t-1"), lambda: chat.history("lee", "t-1")):
            self.assertRaises(PermissionError, call)
        self.assertRaises(ValueError, chat.open, "lee", "t-1")

    def test_new_saver_is_empty(self):
        self.assertEqual(lab.restart_demo(), {"old_turns": 1, "new_before_open": "PermissionError: THREAD_ACCESS_DENIED",
                                              "new_state_after_open": {}})


class Approval(Base):
    def test_nothing_is_written_before_approval(self):
        for scenario in lab.SCENARIOS:
            waiting = lab.run_index(scenario)["waiting"]
            if waiting:
                self.assertEqual((waiting["embedding_calls"], waiting["writes"], waiting["next"]), (0, 0, ["review"]))

    def test_store_is_really_empty_until_approved(self):
        """호출 횟수만 믿지 않고 저장소를 직접 본다."""
        for decision in (False, True):
            jobs = lab.IndexJobs(lab.World())
            jobs.start("kim", "job")
            self.assertEqual((jobs.world.rows, jobs.world.active), ({}, set()))
            jobs.resume("kim", "job", decision)
            self.assertEqual([len(rows) for rows in jobs.world.rows.values()], [3] if decision else [])

    def test_any_changed_page_makes_the_approval_stale(self):
        def last(pages):
            pages[-1] = pages[-1].replace("30일", "60일")

        for change in (last, lambda pages: pages.append("추가된 쪽이다."), lambda pages: pages.pop()):
            jobs = lab.IndexJobs(lab.World())
            jobs.start("kim", "job")
            change(jobs.world.pages)
            self.assertEqual(jobs.resume("kim", "job", True)["code"], "APPROVAL_STALE")
            self.assertEqual(jobs.world.rows, {})

    def test_request_has_no_document_text(self):
        jobs = lab.IndexJobs(lab.World())
        jobs.start("kim", "job")
        task = jobs.graph.get_state(jobs.config("kim", "job")).tasks[0]
        self.assertEqual(set(task.interrupts[0].value), {"request_id", "chunks", "expires_at"})
        self.assertEqual(task.interrupts[0].value["chunks"], 3)

    def test_job_status_is_shown_to_its_owner_only(self):
        jobs = lab.IndexJobs(lab.World())
        jobs.start("kim", "job")
        self.assertRaises(PermissionError, jobs.view, "lee", "job")

    def test_review_is_the_only_way_to_store(self):
        g = lab.build_index_graph(lab.World(), lab.InMemorySaver()).get_graph()
        self.assertEqual({e.source for e in g.edges if e.target == "embed_store"}, {"review"})

    def test_final_states(self):
        want = {"none": ("ACTIVE", None, 1), "duplicate": ("SKIPPED", "DUPLICATE", 0), "parse": ("ERROR", "PARSE_FAILED", 0),
                "expired": ("REJECTED", "APPROVAL_EXPIRED", 0), "file_changed": ("REJECTED", "APPROVAL_STALE", 0),
                "config_changed": ("REJECTED", "APPROVAL_STALE", 0), "verify": ("FAILED", "VERIFY_FAILED", 1)}
        for scenario, expected in want.items():
            final = lab.run_index(scenario)["final"]
            self.assertEqual((final["status"], final["code"], final["writes"]), expected, scenario)

    def test_only_true_approves(self):
        for decision in ("yes", 1, None, {"approve": True}):
            out = lab.run_index("none", decision)
            self.assertEqual((out["resume"], out["final"]["status"]), ("ValueError: DECISION_INVALID", "WAITING_APPROVAL"))

    def test_wrong_answer_keeps_the_job_usable(self):
        jobs = lab.IndexJobs(lab.World())
        jobs.start("kim", "job")
        self.assertRaises(ValueError, jobs.resume, "kim", "job", "yes")
        self.assertRaises(PermissionError, jobs.resume, "lee", "job", True)
        self.assertEqual(jobs.resume("kim", "job", True)["status"], "ACTIVE")
        self.assertRaises(ValueError, jobs.resume, "kim", "job", True)
        self.assertEqual(jobs.world.calls["writes"], 1)

    def test_expiry_boundary(self):
        for extra, status in ((0, "ACTIVE"), (1, "REJECTED")):
            world = lab.World()
            jobs = lab.IndexJobs(world)
            jobs.start("kim", "job")
            world.now += lab.TTL + extra
            self.assertEqual(jobs.resume("kim", "job", True)["status"], status)

    def test_review_restarts_but_earlier_nodes_do_not(self):
        final = lab.run_index()["final"]
        self.assertEqual(final["review_runs"], 2)
        self.assertEqual([t.split(":")[0] for t in final["trace"]].count("check_file"), 1)


class Checks(Base):
    def test_matrix_and_mutants(self):
        self.assertEqual({r["result"] for r in lab.matrix_rows()}, {"PASS"})
        rows = {r["mutant"]: r["failed_rows"] for r in lab.mutate()}
        self.assertEqual(rows, {"no_reset": ["Q2", "Q3", "Q4", "T1"], "error_to_abstain": ["Q4"], "no_owner_check": ["T2", "I4"],
                                "truthy_approval": ["I3"], "no_expiry": ["I8"], "no_recheck": ["I9", "I10"],
                                "write_before_review": ["I1", "I2"], "keep_draft": []})
        self.assertTrue(all((r["result"] == "KILLED") == bool(r["failed_rows"]) for r in lab.mutate()))
        self.assertEqual(lab.MUTANT, set())

    def test_stream_prints_key_names_only(self):
        self.assertEqual(cli("stream", "--fault", "retrieve")[1].splitlines(), [
            "open_turn: answer,code,draft,evidence_status,hits,model_calls,selected,sources,status,trace",
            "retrieve: answer,code,sources,status,trace", "close_turn: draft,source_history,trace,turns"])

    def test_cli(self):
        self.assertEqual(cli("matrix")[0], 0)
        self.assertEqual(cli("compare")[0], 1)
        code, out = cli("chat", "--no-reset")
        self.assertEqual((code, json.loads(out)["turns"][1]["model_calls"], lab.MUTANT), (0, 1, set()))
        for args in (("ask", "--fault", "typo"), ("index", "--scenario", "typo"), ("ask", "--question", " ")):
            with self.assertRaises(SystemExit) as caught:
                cli(*args)
            self.assertEqual(caught.exception.code, 2)

    def test_every_command_prints(self):
        for args in (("diagram", "--graph", "fixed"), ("diagram", "--graph", "indexing"), ("diagram",), ("ask",), ("stream",), ("command",),
                     ("threads",), ("history",), ("restart",), ("index",), ("mutate",)):
            code, out = cli(*args)
            self.assertEqual(code, 0, args)
            self.assertTrue(out.strip(), args)


if __name__ == "__main__":
    unittest.main()
