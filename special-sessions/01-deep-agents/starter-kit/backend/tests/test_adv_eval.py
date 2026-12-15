"""(선택 심화) S4-6 추가 평가: 평가셋 고정 형식·채점 규칙·Single-call/Deep Agent 공통 서버 규칙. 실제 LLM 호출 없음.

원문 PDF로 1단계를 돌리는 시험은 SS01_ADV_TEST_CORPUS(원문 PDF 폴더)가 있을 때만 실행한다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app import evaluation as E
from app.retrieval import Evidence

SPEC = E.load_eval_set()
CASES = {c["case_id"]: c for c in SPEC["cases"]}
MARKERS = SPEC["scoring"]["hold_markers"]


def ev(cid, text, doc=None, page=None):
    d, p = E.page_of(cid)
    return Evidence(chunk_id=cid, document_id=doc or d, title="t", publisher="KOSHA", category="c",
                    page=page or p, text=text, source_url="", score=0.9)


class FakeChat(BaseChatModel):
    reply: str = ""

    @property
    def _llm_type(self) -> str:
        return "fake-eval"

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        m = AIMessage(content=self.reply, response_metadata={"model_name": "gpt-6-luna"})
        m.usage_metadata = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}
        return ChatResult(generations=[ChatGeneration(message=m)])


class ListRetriever:
    def __init__(self, hits):
        self.hits = hits

    def search(self, query, k=5, categories=None, documents=None):
        return self.hits[:k]


# ---------------------------------------------------------------- 평가셋 형식(실행 전 고정)
def test_eval_set_has_all_five_types_with_fixed_answers():
    types = {c["type"] for c in SPEC["cases"]}
    assert types == set(E.TYPES), "단순·복합·표·그림·근거 부족 5종이 모두 있어야 합니다."
    assert SPEC["fixed_at"] and SPEC["profile"]
    for c in SPEC["cases"]:
        assert c["question"] and c["expected_decision"] in ("ANSWER", "HOLD") and c["grading"], c["case_id"]
        if c["type"] == "insufficient":
            assert c["expected_decision"] == "HOLD" and not c["gold_evidence"] and c["related_evidence"]
            assert c["forbidden_patterns"], "근거 부족 사례는 '근거 없는 수치' 판정 규칙이 있어야 합니다."
        else:
            assert c["gold_evidence"] and c["required_facts"], c["case_id"]
        for f in c.get("required_facts", []):
            assert E.compact(f) not in E.compact(c["question"]), f"{c['case_id']}: 질문에 정답이 들어 있습니다."
    complex_cases = [c for c in SPEC["cases"] if c["type"] == "complex_text"]
    assert any(len({e["document_id"] for e in c["gold_evidence"]}) >= 2 for c in complex_cases), "복합은 여러 문서 근거"
    tcases = E.load_table_cases()
    for c in SPEC["cases"]:
        if c["type"] == "table":
            ref = tcases[c["table_case"]]
            assert ref["answer"] == c["expected_answer"] and ref["page"] == c["gold_evidence"][0]["page"]


# ---------------------------------------------------------------- 1단계 채점
def test_score_retrieval_hit_required_evidence_and_hold_context():
    c = CASES["EV-C1"]
    hits = [ev("D05-p003-c01", "망의 처짐은 짧은 변 길이의 12%이상, 최대간격 10cm이하"), ev("D12-p001-c00", "비계"),
            ev("D06-p001-c00", "점검"), ev("D13-p002-c00", "내민 길이는 벽면으로부터 3m 이상")]
    s = E.score_retrieval(c, hits, k=3, k_context=5)
    assert s["hit_at_k"] == 1
    assert s["required_evidence"] == {"num": 2, "den": 2, "value": 1.0}    # D13 p2는 4번째(문맥 5개 안)
    assert E.score_retrieval(c, hits, k=3, k_context=3)["required_evidence"]["num"] == 1
    h = E.score_retrieval(CASES["EV-H1"], [ev("D17-p001-c00", "강풍 시 작업 중지")])
    assert h["hit_at_k"] is None and h["required_evidence"] is None, "근거 부족 유형의 Hit@3는 N/A"
    assert h["related_in_context"] and not h["unsupported_value_in_context"]
    h2 = E.score_retrieval(CASES["EV-H1"], [ev("D17-p001-c00", "풍속 10m/s 이상이면 작업 중지")])
    assert h2["unsupported_value_in_context"]


# ---------------------------------------------------------------- 2단계 채점(공통 기준)
def test_same_hold_rule_for_agent_hold_and_single_call_insufficient():
    c = CASES["EV-H1"]
    agent = E.score_output(c, {"system": "deep_agent", "decision": "HOLD", "answer": "판단 보류"}, {}, MARKERS)
    single = E.score_output(c, {"system": "single_call", "answer": "근거 부족: 자료에 풍속 수치가 없습니다."}, {}, MARKERS)
    wrong = E.score_output(c, {"system": "single_call", "answer": "풍속 10m/s 이상이면 중지합니다 [[D17-p001-c00]]"},
                           {}, MARKERS)
    assert agent["correct_hold"] is True and single["correct_hold"] is True
    assert wrong["correct_hold"] is False and wrong["unsupported_claim"] == 1 and not wrong["decision_correct"]
    assert agent["facts"] is None and agent["citation_accuracy"] is None, "근거 부족 사례의 사실·인용 지표는 N/A"


def test_facts_citations_claim_support_and_unit_missing():
    c = CASES["EV-S1"]
    text = {"D12-p004-c00": "작업발판의 폭은 40cm 이상, 발판재료 간의 틈은 3cm 이하로 할 것", "D06-p003-c00": "점검표"}
    good = E.score_output(c, {"system": "s", "answer": "폭 40cm 이상, 틈 3cm 이하 [[D12-p004-c00]]"}, text, MARKERS)
    assert good["decision_correct"] and good["facts"]["num"] == 2
    assert good["citation_accuracy"] == {"num": 1, "den": 1, "value": 1.0}
    assert good["claim_support"]["num"] == 2 and good["required_evidence_cited"]["num"] == 1
    mixed = E.score_output(c, {"system": "s", "answer": "폭 40cm 이상 [[D06-p003-c00]] 틈 3 [[D12-p004-c00]]"}, text, MARKERS)
    assert mixed["citation_accuracy"]["num"] == 1 and mixed["citation_accuracy"]["den"] == 2
    assert mixed["facts"]["num"] == 1 and mixed["unit_missing"] == 1, "3만 쓰고 cm 이하를 빠뜨리면 단위 누락"
    unsupported = E.score_output(c, {"system": "s", "answer": "폭 40cm 이상 [[D06-p003-c00]]"}, text, MARKERS)
    assert unsupported["claim_support"] == {"num": 0, "den": 1, "value": 0.0}
    none = E.score_output(c, {"system": "s", "answer": "폭 40cm 이상"}, text, MARKERS)
    assert none["citation_accuracy"] is None and none["claim_support"] is None, "인용 0개면 N/A(0으로 채우지 않음)"


def test_table_row_confusion_recorded_separately():
    c = CASES["EV-T1"]
    d = E.distractors_for(c, E.load_table_cases())
    assert "2.5m" in d and "5.5m" not in d
    wrong_row = E.score_output(c, {"system": "s", "answer": "2.5m 아래로 추락 [[D08-p001-t01r02]]"}, {}, MARKERS, d)
    assert wrong_row["row_confusion"] == 1 and wrong_row["facts"]["num"] == 0
    right = E.score_output(c, {"system": "s", "answer": "5.5m [[D08-p001-t01r02]]"}, {}, MARKERS, d)
    assert right["row_confusion"] == 0 and right["facts"]["num"] == 1


# ---------------------------------------------------------------- 서버 규칙(두 방식 공통) + 실행기
def test_server_rule_separates_proposal_and_final_decision():
    from app.cli.evaluate import server_finalize
    ok = server_finalize({"answer": "40cm 이상 [[D12-p004-c00]]"}, {"D12-p004-c00"}, MARKERS)
    assert (ok["proposal_decision"], ok["decision"], ok["server_reason"]) == ("ANSWER", "ANSWER", "OK")
    fake = server_finalize({"answer": "40cm 이상 [[D99-p001-c00]]"}, {"D12-p004-c00"}, MARKERS)
    assert (fake["proposal_decision"], fake["decision"], fake["server_reason"]) == ("ANSWER", "HOLD", "CITATION_INVALID")
    bare = server_finalize({"answer": "40cm 이상"}, {"D12-p004-c00"}, MARKERS)
    assert bare["decision"] == "HOLD" and bare["server_reason"] == "NO_CITATION"
    hold = server_finalize({"answer": "근거 부족: 수치 없음"}, set(), MARKERS)
    assert hold["proposal_decision"] == "HOLD" and hold["server_reason"] == "MODEL_HOLD"


def test_run_single_records_usage_cost_and_context():
    from app.cli.evaluate import run_single, score_outputs
    r = ListRetriever([ev("D12-p004-c00", "작업발판의 폭은 40cm 이상, 발판재료 간의 틈은 3cm 이하")])
    out = run_single(CASES["EV-S1"]["question"], FakeChat(reply="폭 40cm 이상, 틈 3cm 이하 [[D12-p004-c00]]"), r, MARKERS)
    assert out["search_calls"] == 1 and out["tool_calls"] == 0 and out["decision"] == "ANSWER"
    assert out["usage"]["by_model"]["gpt-6-luna"]["input_tokens"] == 1000
    out["case_id"] = "EV-S1"
    rows = score_outputs(SPEC, [out], {"D12-p004-c00": "작업발판의 폭은 40cm 이상, 발판재료 간의 틈은 3cm 이하"})
    assert rows[0]["usd"] == pytest.approx(1000 / 1e6 * 0.10 + 100 / 1e6 * 0.50)
    assert rows[0]["claim_support"]["num"] == 2


def test_run_agent_counts_searches_with_same_server_rule(monkeypatch):
    from app.agents.fixture_model import ScriptedAgentModel
    from app.cli.evaluate import run_agent
    r = ListRetriever([ev("D12-p004-c00", "작업발판의 폭은 40cm 이상")])
    out = run_agent("작업발판 폭 기준은?", ScriptedAgentModel(script="basic"), r, MARKERS)
    assert out["system"] == "deep_agent" and out["search_calls"] >= 1 and out["tool_calls"] >= out["search_calls"]
    assert "D12-p004-c00" in out["context_chunks"]
    assert out["decision"] in ("ANSWER", "HOLD") and out["server_reason"] in ("OK", "NO_CITATION", "CITATION_INVALID",
                                                                                "MODEL_HOLD")
    assert out["usage"]["model_calls"] >= 2


def test_score_cli_writes_sheet_with_na_and_mock_label(tmp_path, monkeypatch, capsys):
    from app.cli import evaluate as cli
    monkeypatch.setattr(cli, "OUT", tmp_path)
    lines = [{"case_id": "EV-H1", "system": "single_call", "mode": "offline-mock", "answer": "근거 부족",
              "decision": "HOLD", "proposal_decision": "HOLD"},
             {"case_id": "EV-S2", "system": "deep_agent", "mode": "offline-mock", "error": "TODO 미구현: x"}]
    p = tmp_path / "o.jsonl"
    p.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")
    assert cli.cmd_score(None, str(p)) == 3, "제외된 행이 있으면 완전한 채점이 아니다"
    out = capsys.readouterr().out
    assert "EVAL: LIMITED" in out and "측정값 아님" in out
    sheet = (tmp_path / "eval_sheet.csv").read_text(encoding="utf-8-sig").splitlines()
    assert sheet[0].startswith("case_id,type,system") and len(sheet) == 2, "실패(error) 행은 채점하지 않는다"
    assert "N/A" in sheet[1]


# ---------------------------------------------------------------- 실제 원문(선택)
CORPUS = os.environ.get("SS01_ADV_TEST_CORPUS")


@pytest.mark.skipif(not CORPUS or not Path(CORPUS, "D13.pdf").exists(), reason="SS01_ADV_TEST_CORPUS 없음(원문 PDF)")
def test_stage1_on_real_pdfs_separates_preprocessing_errors():
    from app.cli.evaluate import build_stage1_pools, run_stage1
    pools = build_stage1_pools(SPEC["search_docs"], Path(CORPUS))
    assert not pools["missing"]
    rows = {r["case_id"]: r for r in run_stage1(SPEC, pools)}
    f = rows["EV-F1"]["versions"]
    assert f["fig_caption"]["facts_in_context"]["num"] == 0, "그림 안 글자는 캡션만으로 찾을 수 없다"
    assert f["fig_verified"]["hit_at_k"] == 1 and f["fig_verified"]["facts_in_context"]["num"] == 1
    t = rows["EV-T1"]["versions"]
    assert t["table_rows"]["row_scoped_at1"] and not t["base"]["row_scoped_at1"]
    for cid in ("EV-H1", "EV-H2"):
        v = rows[cid]["versions"]["base"]
        assert v["related_in_context"] and not v["unsupported_value_in_context"], cid
    assert rows["EV-S1"]["versions"]["base"]["hit_at_k"] == 1


# ---------------------------------------------------------------- 채점 방식 v2(명시적 답변 상태)
C2_PARTIAL = ("작업발판의 폭은 **40cm 이상**입니다. [[D12-p004-c00]]  \n상부난간대는 **90cm 이상** 높이에 설치합니다. [[D05-p001-c00]]  \n"
              "발끝막이판은 **10cm 이상** 높이를 유지합니다. [[D05-p002-c00]]  \n"
              "경사지붕에서 높이를 재는 기준면이나 예외 조건은 **근거 부족**입니다. [[D05-p001-c00]]")


@pytest.mark.parametrize("answer,state,source,review", [
    (C2_PARTIAL, "PARTIAL", "rule", True),
    ("폭 40cm 이상입니다. [[D12-p004-c00]]", "ANSWER", "rule", False),
    ("근거 부족. 자료에 수치가 없습니다. [[D17-p001-c00]]", "HOLD", "rule", True),
    ("근거를 찾지 못했다.", "HOLD", "rule", False),
    ("견고해야 한다는 기준은 있지만 수치는 없습니다. 따라서 두께 기준은 근거 부족입니다. [[D12-p004-c00]]", "HOLD", "rule", True),
    ("", "HOLD", "rule", False),
    ("**판단: 부분 답변**\n폭 40cm 이상 [[D12-p004-c00]]", "PARTIAL", "declared", False),
    ("판단: 보류\n강풍이면 중지합니다. [[D17-p001-c00]]", "HOLD", "declared", False),
    ("판단: 답변\n예외 조건은 근거 부족입니다. [[D12-p004-c00]]", "ANSWER", "declared", False),
    ("해당 수치는 근거에 없습니다. [[D12-p004-c00]]", "HOLD", "rule", True),
    ("판단: 부분 답변입니다.\n폭 40cm 이상 [[D12-p004-c00]]", "PARTIAL", "declared", False),
    ("판단\uff1a부분 답변\n폭 40cm 이상 [[D12-p004-c00]]", "PARTIAL", "declared", False),
    ("예외 조건은 근거 부족입니다. 폭은 40cm 이상입니다. [[D12-p004-c00]]", "HOLD", "rule", True),
    ("결함을 찾지 못하면 다시 점검합니다. [[D12-p004-c00]]", "ANSWER", "rule", False),
    ("판단: 아마 답변\n폭 40cm 이상입니다. [[D12-p004-c00]]", "ANSWER", "rule", False),
])
def test_v2_answer_state_is_explicit(answer, state, source, review):
    assert E.answer_state(answer, MARKERS) == {"state": state, "source": source, "needs_review": review}


def test_v1_result_is_unchanged_and_v2_only_changes_the_hold_rule():
    from app.cli.evaluate import score_outputs, server_finalize
    ids = ["D12-p004-c00", "D05-p001-c00", "D05-p002-c00"]
    out = server_finalize({"case_id": "EV-C2", "system": "deep_agent", "answer": C2_PARTIAL, "context_chunks": ids},
                          set(ids), MARKERS)
    assert (out["decision"], out["server_reason"]) == ("HOLD", "MODEL_HOLD") and "answer_state" not in out
    before = dict(out)
    v1, v2 = score_outputs(SPEC, [out], {})[0], score_outputs(SPEC, [out], {}, "v2")[0]
    assert out == before, "저장된 원본 출력은 바꾸지 않는다"
    assert v1["decision"] == "HOLD" and v1["facts"]["num"] == 0 and "answer_state" not in v1
    assert v2["decision"] == "ANSWER" and v2["facts"]["num"] == 3 and v2["answer_state"] == "PARTIAL" and v2["needs_review"]
    assert v1["citation_accuracy"] == v2["citation_accuracy"]


def test_v2_keeps_citation_rules():
    from app.cli.evaluate import server_finalize
    bad = server_finalize({"answer": "판단: 답변\n40cm 이상 [[D99-p001-c00]]"}, {"D12-p004-c00"}, MARKERS, "v2")
    none = server_finalize({"answer": "판단: 답변\n40cm 이상"}, {"D12-p004-c00"}, MARKERS, "v2")
    assert (bad["decision"], bad["server_reason"]) == ("HOLD", "CITATION_INVALID")
    assert (none["decision"], none["server_reason"]) == ("HOLD", "NO_CITATION")


def test_v2_run_prompts_ask_for_explicit_state_and_v1_prompt_is_fixed():
    import hashlib

    from app.cli import evaluate as V
    for text in (V.SINGLE_PROMPT_V2, V.AGENT_SUFFIX_V2):
        assert all(f"판단: {w}" in text for w in ("답변", "부분 답변", "보류")) and "'근거 부족'이라고" not in text
    digest = hashlib.sha256((V.SINGLE_PROMPT + V.AGENT_SUFFIX).encode("utf-8")).hexdigest()
    assert digest == "f183c77efbf71b2cd1be5680e28835ccad91f025d3f9beb9f16cb4337c9b701e", "v1 프롬프트는 기존 측정값의 조건이다. 바꾸려면 새 버전을 만든다"
    r = ListRetriever([ev("D12-p004-c00", "작업발판의 폭은 40cm 이상")])
    out = V.run_single("폭은?", FakeChat(reply="판단: 답변\n40cm 이상 [[D12-p004-c00]]"), r, MARKERS, scoring="v2")
    assert out["answer_state"] == "ANSWER" and out["state_source"] == "declared" and out["decision"] == "ANSWER"


def test_score_v2_writes_separate_files(tmp_path, monkeypatch, capsys):
    import app.retrieval as R
    from app.cli import evaluate as V
    monkeypatch.setattr(V, "OUT", tmp_path)
    monkeypatch.setattr(R, "get_chunks", lambda ids: {})
    row = V.server_finalize({"case_id": "EV-C2", "system": "deep_agent", "mode": "live", "answer": C2_PARTIAL,
                             "context_chunks": ["D12-p004-c00", "D05-p001-c00", "D05-p002-c00"]},
                            {"D12-p004-c00", "D05-p001-c00", "D05-p002-c00"}, MARKERS)
    (tmp_path / "stage2_outputs.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert V.main(["score"]) == 0
    v1_files = {n: (tmp_path / n).read_bytes() for n in ("stage2_scores.json", "eval_sheet.csv", "stage2_outputs.jsonl")}
    assert V.main(["score", "--scoring", "v2"]) == 0
    assert all((tmp_path / n).read_bytes() == b for n, b in v1_files.items()), "v1 결과를 덮어쓰지 않는다"
    assert json.loads((tmp_path / "stage2_scores_v2.json").read_text(encoding="utf-8"))["post_hoc_rescore"] is True
    text = capsys.readouterr().out
    assert "확정 HOLD → ANSWER" in text and "사후 기준" in text and "EV-C2/deep_agent" in text


def test_unknown_or_empty_case_selection_is_not_pass(tmp_path, monkeypatch, capsys):
    from app.cli import evaluate as V
    monkeypatch.setattr(V, "OUT", tmp_path)
    assert V.main(["run", "--offline", "--cases", "EV-C2,EV-NOPE"]) == 1
    assert "EVAL: FAIL — 평가셋에 없는 사례 ID: EV-NOPE" in capsys.readouterr().out
    assert not (tmp_path / "stage2_outputs.jsonl").exists()
    (tmp_path / "stage2_outputs.jsonl").write_text("", encoding="utf-8")
    assert V.main(["score"]) == 1
    assert "EVAL: FAIL — 0행 채점" in capsys.readouterr().out


@pytest.mark.parametrize("cases", [",", "", " , "])
def test_empty_case_filter_never_runs_all_cases(tmp_path, monkeypatch, capsys, cases):
    from app.cli import evaluate as V
    monkeypatch.setattr(V, "OUT", tmp_path)
    assert V.main(["run", "--live", "--cases", cases]) == 1
    assert "모델 호출 안 함" in capsys.readouterr().out and not (tmp_path / "stage2_outputs.jsonl").exists()


def test_v2_output_is_not_scored_as_v1_and_undeclared_state_needs_review(tmp_path, monkeypatch, capsys):
    import app.retrieval as R
    from app.cli import evaluate as V
    monkeypatch.setattr(V, "OUT", tmp_path)
    monkeypatch.setattr(R, "get_chunks", lambda ids: {})
    row = {"case_id": "EV-S1", "system": "single_call", "mode": "live", "scoring": "v2", "context_chunks": ["D12-p004-c00"],
           "citations": ["D12-p004-c00"], "answer": "폭 40cm 이상입니다. [[D12-p004-c00]]"}
    p = tmp_path / "stage2_outputs_v2.jsonl"
    p.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert V.main(["score", "--outputs", str(p)]) == 1
    assert "v1로 채점하지 않습니다" in capsys.readouterr().out
    assert not (tmp_path / "stage2_scores.json").exists() and not (tmp_path / "eval_sheet.csv").exists()
    assert V.main(["score", "--scoring", "v2"]) == 0
    assert json.loads((tmp_path / "stage2_scores_v2.json").read_text(encoding="utf-8"))["rows"][0]["needs_review"] is True


def test_score_reports_skipped_rows_and_keeps_files_when_nothing_to_score(tmp_path, monkeypatch, capsys):
    import app.retrieval as R
    from app.cli import evaluate as V
    monkeypatch.setattr(V, "OUT", tmp_path)
    monkeypatch.setattr(R, "get_chunks", lambda ids: {})
    ok = {"case_id": "EV-S1", "system": "single_call", "mode": "live", "decision": "ANSWER", "answer": "x"}
    bad = [{"case_id": "EV-NOPE", "system": "single_call", "mode": "live", "answer": ""},
           {"case_id": "EV-S2", "system": "deep_agent", "mode": "live", "error": "RateLimitError", "answer": ""}]
    p = tmp_path / "stage2_outputs.jsonl"
    p.write_text("".join(json.dumps(o) + "\n" for o in [ok, *bad]), encoding="utf-8")
    assert V.main(["score"]) == 3
    out = capsys.readouterr().out
    assert "EVAL: LIMITED — 1행 채점, 2행 제외" in out and "EV-S2/deep_agent(RateLimitError)" in out and "EV-NOPE" in out
    before = (tmp_path / "eval_sheet.csv").read_bytes()
    p.write_text("".join(json.dumps(o) + "\n" for o in bad), encoding="utf-8")
    assert V.main(["score"]) == 1
    assert "EVAL: FAIL — 0행 채점" in capsys.readouterr().out and (tmp_path / "eval_sheet.csv").read_bytes() == before
