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
    assert cli.cmd_score(None, str(p)) == 0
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
