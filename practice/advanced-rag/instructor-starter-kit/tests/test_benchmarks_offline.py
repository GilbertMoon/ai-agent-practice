"""Chapter 02 Lesson 17.5 benchmarks and Tool Calling labs: offline regression (no model call, no DB).

* approval gates: without --approved no model client is even constructed
* Tool Calling: strict schema, allow-list, and a spy proving blocked calls never execute the function
* E2E orchestration with a scripted fake chat model (FIXTURE, not a LIVE record): tool_choice auto -> none,
  ToolMessage tool_call_id == original id, an extra tool call in the final answer fails the run
* final-answer validator: known shapes accepted, count statements and wrong quantities rejected
* recorded LIVE results (results/, sanitized): totals recomputed, no raw provider ID or local path
"""
import json
import re
import socket
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import ValidationError

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
RESULTS = BENCH / "results"
sys.path.insert(0, str(BENCH))

import live_benchmark  # noqa: E402
import live_stream_benchmark  # noqa: E402
import live_tool_calling as ltc  # noqa: E402
import live_tool_e2e as e2e  # noqa: E402
import revalidate_live_results  # noqa: E402
import test_factual_check  # noqa: E402
import tool_message_test  # noqa: E402
import tool_security_test  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real_connect = socket.socket.connect

    def loopback_only(sock, address, *a, **k):
        # asyncio on Windows connects a local socket pair for its event loop; anything else is a real call.
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"real network access attempted: {host}")
        return real_connect(sock, address, *a, **k)

    def refuse(*a, **k):
        raise AssertionError("real network access attempted")
    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setattr(socket, "create_connection", refuse)


class NoClient:
    """Stands in for ChatOpenAI where a gate must stop before any model client exists."""

    def __init__(self, *a, **k):
        raise AssertionError("model client constructed without approval")


# ---------------------------------------------------------------- approval gates
@pytest.mark.parametrize("module, argv", [
    (live_benchmark, ["live_benchmark.py"]),
    (live_stream_benchmark, ["live_stream_benchmark.py"]),
    (ltc, ["live_tool_calling.py", "live"]),
    (e2e, ["live_tool_e2e.py"]),
])
def test_b01_live_requires_approval_and_builds_no_client(module, argv, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(module, "ChatOpenAI", NoClient)
    monkeypatch.setattr(module, "preflight", lambda *a: pytest.fail("preflight before approval"))
    assert module.main() == 2
    assert "LIVE HOLD: approval required" in capsys.readouterr().out


def test_b02_async_runner_reuses_one_loop_offline(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["live_benchmark.py", "--test-async"])
    monkeypatch.setattr(live_benchmark, "ChatOpenAI", NoClient)
    assert live_benchmark.main() == 0


def test_b03_call_caps_are_the_documented_ones():
    assert live_benchmark.MAX_MODEL_CALLS == 24 and live_stream_benchmark.MAX_MODEL_CALLS == 4


class _Closer:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class EmDashChat:
    """FIXTURE model: its answer holds an em dash, which a cp949 console cannot encode."""

    last = None

    def __init__(self, *a, **k):
        self.root_client = _Closer()
        EmDashChat.last = self

    def with_structured_output(self, *a, **k):
        from langchain_core.runnables import RunnableLambda
        raw = AIMessage(content="답변 — 완료",
                        usage_metadata={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2})
        return RunnableLambda(lambda _x: {"raw": raw, "parsed": None, "parsing_error": None})


def test_b05_cp949_console_does_not_lose_the_run(monkeypatch):
    """A non-cp949 character in a model answer must not abort the run: report saved, client closed."""
    import io
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp949")
    saved = []
    monkeypatch.setattr(sys, "argv", ["live_benchmark.py", "--approved"])
    monkeypatch.setattr(sys, "stdout", console)
    monkeypatch.setenv("CHAT_MODEL", "fixture-model")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-not-a-key")
    monkeypatch.setattr(live_benchmark, "preflight", lambda *a: True)
    monkeypatch.setattr(live_benchmark, "ChatOpenAI", EmDashChat)
    monkeypatch.setattr(live_benchmark, "save_report", lambda *a, **k: saved.append(k))
    result = live_benchmark.main()
    console.flush()
    out = console.buffer.getvalue().decode("cp949")
    assert result == 1  # the fixture answer has no parsed output, so the run fails validation
    assert "\\u2014" in out  # escaped, not raised
    assert "UNEXPECTED_ERROR" not in out
    assert saved and saved[0]["status"] == "FAIL" and saved[0]["stop_reason"]
    assert EmDashChat.last.root_client.closed


def test_b04_env_file_is_the_kit_env_not_the_cwd():
    kit_env = Path(__file__).resolve().parents[1] / ".env"
    assert ltc.ENV_FILE == kit_env == live_benchmark.ENV_FILE == live_stream_benchmark.ENV_FILE


# ---------------------------------------------------------------- tool security
def test_t01_security_script_all_ten_cases_pass():
    assert len(tool_security_test.TEST_CASES) == 10
    assert tool_security_test.main() == 0


class Spy:
    def __init__(self, real):
        self.real, self.calls = real, 0
        self.args_schema = real.args_schema  # execute_tool validates with the tool's own schema

    def invoke(self, args):
        self.calls += 1
        return self.real.invoke(args)


BLOCKED = [(label, name, args, err) for label, name, args, err, _ in tool_security_test.TEST_CASES if err]


@pytest.mark.parametrize("label, name, args, err", BLOCKED, ids=[b[0] for b in BLOCKED])
def test_t02_blocked_requests_never_execute_the_function(label, name, args, err, monkeypatch):
    spy = Spy(ltc.calculate_shortage)
    monkeypatch.setitem(ltc.TOOL_REGISTRY, "calculate_shortage", spy)
    with pytest.raises(err):
        ltc.execute_tool(name, args)
    assert spy.calls == 0


def test_t03_valid_request_executes_exactly_once(monkeypatch):
    spy = Spy(ltc.calculate_shortage)
    monkeypatch.setitem(ltc.TOOL_REGISTRY, "calculate_shortage", spy)
    result, ms = ltc.execute_tool("calculate_shortage", {"required": 10, "available": 8})
    assert spy.calls == 1 and result == {"required": 10, "available": 8, "shortage": 2, "sufficient": False}
    assert ms >= 0


def test_t04_registry_is_an_allow_list_of_one():
    assert set(ltc.TOOL_REGISTRY) == {"calculate_shortage"}
    cfg = ltc.ShortageInput.model_config
    assert cfg["strict"] is True and cfg["extra"] == "forbid"


def test_t05_offline_tool_lab_passes():
    assert ltc.offline() == 0


# ---------------------------------------------------------------- ToolMessage from the recorded LIVE call
def test_m01_tool_message_from_sanitized_live_record(capsys):
    assert tool_message_test.main([]) == 0
    out = capsys.readouterr().out
    assert "SOURCE: LIVE_RECORD_SANITIZED" in out and "TOOL_CALL_ID_MATCH: PASS" in out
    assert "MODEL_API_CALLS: 0" in out


def test_m02_tool_message_raw_log_path_still_supported(tmp_path, capsys):
    call = json.loads((RESULTS / "live_tool_selection_record_20261211.json").read_text(encoding="utf-8"))
    log = ("LIVE TOOL SELECTION: PASS\nTOOL_CALLS: " + json.dumps(call["tool_calls"], ensure_ascii=False)
           + "\nDB_WRITES: 0\n")
    path = tmp_path / "selection.txt"
    path.write_bytes(log.encode("utf-16"))                     # PowerShell redirect encoding
    assert tool_message_test.main(["--log", str(path)]) == 0
    assert "SOURCE: LIVE_LOG_RAW" in capsys.readouterr().out


# ---------------------------------------------------------------- final-answer validator
ACCEPTED = ["안전대는 2개 부족합니다.", "안전대가 2개 부족합니다.", "안전대는 총 2개가 부족합니다.",
            "부족 수량은 2개입니다.", "부족한 수량은 두 개입니다.", "2개입니다.", "2개", "두 개가 부족합니다."]
REJECTED = ["안전대는 2개입니다.", "안전대가 2개입니다.", "안전대의 2개입니다.",   # count, not shortage
            "안전대는 3개 부족합니다.", "12개가 부족합니다.", "안전대는 2개 부족하지 않습니다.",
            "부족 수량은 2개가 아닙니다.", "2개 또는 3개가 부족합니다.", "", "부족합니다."]


@pytest.mark.parametrize("text", ACCEPTED)
def test_v01_final_answer_accepts_known_shapes(text):
    assert e2e.validate_final_answer(text)


@pytest.mark.parametrize("text", REJECTED)
def test_v02_final_answer_rejects_wrong_or_ambiguous(text):
    assert not e2e.validate_final_answer(text)


def test_v03_recorded_live_answer_still_accepted():
    rec = json.loads((RESULTS / "live_tool_e2e_result_20261211_120708_075466.json").read_text(encoding="utf-8"))
    assert e2e.validate_final_answer(rec["final_answer"])


def test_v04_synthetic_factual_check_script():
    assert test_factual_check.main() == 0


# ---------------------------------------------------------------- E2E orchestration with a scripted fake model
CALL_ID = "call_FIXTURE_0001"


def usage(i, o, reasoning=0):
    return {"input_tokens": i, "output_tokens": o, "total_tokens": i + o,
            "output_token_details": {"reasoning": reasoning}}


def tool_call(name="calculate_shortage", args=None, cid=CALL_ID):
    return {"name": name, "args": args or {"required": 10, "available": 8}, "id": cid, "type": "tool_call"}


class FakeChat:
    """Scripted chat model (FIXTURE). Records tool_choice and the messages of every call."""

    def __init__(self, responses):
        self.responses, self.calls, self.closed = list(responses), [], False
        fake = self

        class Client:
            def close(self):
                fake.closed = True
        self.root_client = Client()

    def bind_tools(self, tools, tool_choice=None):
        fake = self

        class Bound:
            def invoke(self, messages):
                fake.calls.append((tool_choice, list(messages)))
                return fake.responses.pop(0)
        return Bound()


@pytest.fixture
def run_e2e(monkeypatch):
    monkeypatch.setenv("CHAT_MODEL", "fixture-model")
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder-key")
    monkeypatch.setattr(e2e, "preflight", lambda *a: True)
    reports = []
    monkeypatch.setattr(e2e, "save_report", reports.append)       # never write into the repository

    def run(responses):
        fake = FakeChat(responses)
        monkeypatch.setattr(e2e, "ChatOpenAI", lambda **kw: fake)
        code = e2e.live(approved=True)
        return code, reports[-1], fake
    return run


def test_e01_e2e_pass_two_calls_one_tool_and_matching_id(run_e2e):
    code, rep, fake = run_e2e([
        AIMessage(content="", tool_calls=[tool_call()], usage_metadata=usage(200, 23)),
        AIMessage(content="안전대는 2개 부족합니다.", usage_metadata=usage(260, 62, 46)),
    ])
    assert code == 0 and rep["status"] == "PASS"
    assert rep["model_call_attempts"] == 2 and rep["tool_executions"] == 1 and rep["db_writes"] == 0
    assert [c[0] for c in fake.calls] == ["auto", "none"]                 # no tool use in the final call
    assert [type(m).__name__ for m in fake.calls[1][1]] == [
        "SystemMessage", "HumanMessage", "AIMessage", "ToolMessage"]       # tool result follows its call
    tool_msgs = [m for m in fake.calls[1][1] if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 1 and tool_msgs[0].tool_call_id == CALL_ID
    assert json.loads(tool_msgs[0].content)["shortage"] == 2
    assert rep["total_usage"] == {"input_tokens": 460, "output_tokens": 85, "total_tokens": 545,
                                  "reasoning_tokens": 46}                 # reasoning is inside output tokens
    assert fake.closed


def test_e02_extra_tool_call_in_final_answer_fails(run_e2e):
    code, rep, _ = run_e2e([
        AIMessage(content="", tool_calls=[tool_call()], usage_metadata=usage(200, 23)),
        AIMessage(content="", tool_calls=[tool_call(cid="call_FIXTURE_0002")], usage_metadata=usage(260, 20)),
    ])
    assert code == 1 and rep["failed_stage"] == "FINAL_ANSWER" and rep["tool_executions"] == 1


@pytest.mark.parametrize("call, error", [
    (tool_call(name="delete_records"), "ValueError"),
    (tool_call(args={"required": "10", "available": 8}), "ValidationError"),
    (tool_call(args={"required": 10, "available": 8, "admin": True}), "ValidationError"),
    (tool_call(args={"required": 12, "available": 8}), "ValueError"),
    (tool_call(cid=""), "ValueError"),
])
def test_e03_invalid_first_call_stops_before_tool_and_second_call(run_e2e, call, error):
    code, rep, fake = run_e2e([AIMessage(content="", tool_calls=[call], usage_metadata=usage(200, 23))])
    assert code == 1 and rep["failed_stage"] == "TOOL_SELECTION" and rep["error_type"] == error
    assert rep["tool_executions"] == 0 and rep["model_call_attempts"] == 1 and len(fake.calls) == 1


def test_e03b_invalid_tool_call_stops_before_tool(run_e2e):
    bad = AIMessage(content="", invalid_tool_calls=[{
        "type": "invalid_tool_call", "name": "calculate_shortage", "args": "{not json",
        "id": "call_FIXTURE_0003", "error": "malformed arguments"}], usage_metadata=usage(200, 23))
    code, rep, fake = run_e2e([bad])
    assert code == 1 and rep["failed_stage"] == "TOOL_SELECTION" and rep["tool_executions"] == 0
    assert len(fake.calls) == 1


def test_e04_wrong_final_answer_fails(run_e2e):
    code, rep, _ = run_e2e([
        AIMessage(content="", tool_calls=[tool_call()], usage_metadata=usage(200, 23)),
        AIMessage(content="안전대는 2개입니다.", usage_metadata=usage(260, 10)),
    ])
    assert code == 1 and rep["failed_stage"] == "FINAL_ANSWER" and rep["error_type"] == "ValueError"


# ---------------------------------------------------------------- recorded LIVE results (sanitized)
def load(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def bench_details(rep):
    rows = rep["warmup"] + [r for v in rep["measurements"].values() for r in v]
    return [d for r in rows for d in r["response_details"]]


def test_r01_prompt_v2_benchmark_totals_recomputed():
    rep = load("live_benchmark_v3_result_20261211_115337_543753.json")
    details = bench_details(rep)
    assert rep["status"] == "PASS" and rep["model"] == "gpt-6-luna" and len(details) == 24
    assert all(d["status"] == "PASS" for d in details) and rep["async_loop_reuse_verified"] is True
    tin = sum(d["usage"]["input_tokens"] for d in details)
    tout = sum(d["usage"]["output_tokens"] for d in details)
    assert (tin, tout, tin + tout) == (8592, 1342, 9934)
    assert (rep["total_usage"]["total_input_tokens"], rep["total_usage"]["total_output_tokens"],
            rep["total_usage"]["total_tokens"]) == (8592, 1342, 9934)
    s = {r["method"]: r for r in rep["summary"]}
    assert (s["invoke"]["median_ms"], s["batch"]["median_ms"], s["async"]["median_ms"]) == (2520.24, 1368.62, 1291.08)
    assert [s[m]["total_tokens"] for m in ("invoke", "batch", "async")] == [2490, 2495, 2474]


def test_r02_prompt_v2_stream_totals_recomputed():
    rep = load("live_stream_result_20261211_115154_655590.json")
    rows = rep["warmup"] + rep["measurements"]
    assert rep["status"] == "PASS" and len(rows) == 4 and all(r["status"] == "PASS" for r in rows)
    tin, tout = sum(r["input_tokens"] for r in rows), sum(r["output_tokens"] for r in rows)
    assert (tin, tout, tin + tout) == (1432, 226, 1658)
    assert (rep["summary"]["median_first_content_ms"], rep["summary"]["median_total_ms"]) == (1221.06, 1402.01)


def test_r03_prompt_v2_combined_28_of_28():
    b = load("live_benchmark_v3_result_20261211_115337_543753.json")["total_usage"]
    s = load("live_stream_result_20261211_115154_655590.json")["summary"]
    assert b["total_input_tokens"] + s["total_input_tokens"] == 10024
    assert b["total_output_tokens"] + s["total_output_tokens"] == 1568
    assert b["total_tokens"] + s["total_tokens"] == 11592


def test_r04_failure_history_is_preserved():
    v1 = load("live_benchmark_result_20261211_113050_287067.json")
    fails = [(d["failed_stage"], d["error_type"]) for d in bench_details(v1) if d["status"] != "PASS"]
    assert v1["status"] == "FAIL" and sorted(set(fails)) == [("API_CALL", "RuntimeError"),
                                                            ("FACTUAL_VALIDATION", "ValueError")]
    assert fails.count(("API_CALL", "RuntimeError")) == 3 and fails.count(("FACTUAL_VALIDATION", "ValueError")) == 5
    s1 = load("live_stream_result_20261211_114728_123012.json")
    bad = [r for r in s1["warmup"] + s1["measurements"] if r["status"] != "PASS"]
    assert s1["status"] == "FAIL" and len(bad) == 1 and bad[0]["failed_stage"] == "STRUCTURED_OUTPUT"


def test_r05_revalidation_generalised(tmp_path, monkeypatch, capsys):
    for name, expected in [("live_benchmark_result_20261211_113050_287067.json", (24, 21, 0, 3, 5, 0)),
                           ("live_benchmark_v3_result_20261211_115337_543753.json", (24, 24, 0, 0, 0, 0))]:
        copy = tmp_path / name
        copy.write_text((RESULTS / name).read_text(encoding="utf-8"), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", ["revalidate_live_results.py", "--report", str(copy)])
        assert revalidate_live_results.main() == 0
        out = json.loads(copy.with_name(copy.stem + "_revalidated.json").read_text(encoding="utf-8"))
        assert (out["total_requests"], out["validation_pass"], out["validation_fail"], out["no_response"],
                out["recovered"], out["regressed"]) == expected
        assert out["source_report"] == name and out["model_api_calls"] == 0


def test_r05b_revalidation_missing_answer_after_api_success_is_a_failure(tmp_path, monkeypatch):
    rep = load("live_benchmark_v3_result_20261211_115337_543753.json")
    target = rep["measurements"]["invoke"][0]["response_details"][0]
    target["model_response"], target["failed_stage"] = None, "STRUCTURED_OUTPUT"
    src, out = tmp_path / "r.json", tmp_path / "local" / "out.json"
    out.parent.mkdir()
    src.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["revalidate_live_results.py", "--report", str(src), "--out", str(out)])
    assert revalidate_live_results.main() == 1
    summary = json.loads(out.read_text(encoding="utf-8"))
    assert (summary["validation_fail"], summary["no_response"], summary["validator_status"]) == (1, 0, "FAIL")
    assert not (tmp_path / "r_revalidated.json").exists()  # --out keeps the default sibling untouched


def test_r05c_revalidation_rejects_stream_reports(tmp_path, monkeypatch):
    name = "live_stream_result_20261211_115154_655590.json"
    copy = tmp_path / name
    copy.write_text((RESULTS / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["revalidate_live_results.py", "--report", str(copy)])
    assert revalidate_live_results.main() == 2


def test_r06_e2e_record_ids_still_match_after_masking():
    rec = load("live_tool_e2e_result_20261211_120708_075466.json")
    assert rec["tool_message"]["tool_call_id"] == rec["tool_call"]["id"] and "REDACTED" in rec["tool_call"]["id"]
    assert rec["total_usage"] == {"input_tokens": 460, "output_tokens": 85, "total_tokens": 545,
                                  "reasoning_tokens": 46}


def test_r07_results_hold_no_raw_identifier_or_local_path():
    raw_id = re.compile(r"\b(?:call|fc|msg|resp|chatcmpl)[_-](?!REDACTED)[A-Za-z0-9]{8,}\b")
    local = re.compile(r"\b[A-Za-z]:(?:\\\\|/(?!/))|/(?:home|Users)/")  # C:\\ or C:/ (not https://)
    secret = re.compile(r"sk-[A-Za-z0-9_-]{16,}|lsv2_[a-z]{2}_[A-Za-z0-9]{8,}|eyJ[A-Za-z0-9_-]{10,}")
    files = sorted(RESULTS.glob("*.json"))
    assert len(files) >= 8
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not raw_id.search(text) and not local.search(text) and not secret.search(text), f.name


def test_r08_schema_strictness_unchanged():
    with pytest.raises(ValidationError):
        ltc.ShortageInput.model_validate({"required": True, "available": 8})
