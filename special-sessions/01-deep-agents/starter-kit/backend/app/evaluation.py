"""(선택 심화) S4-6 추가 평가: 평가셋 5종(단순 텍스트·복합 텍스트·표·그림·근거 부족)의 채점 규칙.

- 1단계(전처리·검색): 같은 원문·같은 질문·같은 검색 방식으로 색인 버전(기본 쪽 텍스트 / 표 행 / 그림 설명)을 비교한다.
- 2단계(답변): 같은 색인·같은 모델·같은 질문으로 Single-call과 Deep Agent의 출력을 **같은 기준**으로 채점한다.
여기의 함수는 입력(사례·출력·청크 본문)만 보고 점수를 낸다. 모델·DB를 부르지 않는다.
적용되지 않는 지표는 None(화면·CSV에는 N/A)이다. 0으로 채우지 않는다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.config import DATA_DIR
from app.decisions import citations

EVAL_SET = DATA_DIR / "eval" / "eval_set.json"
TABLE_CASES = DATA_DIR / "eval" / "table_cases.json"
TYPES = ("simple_text", "complex_text", "table", "figure", "insufficient")
TYPE_LABEL = {"simple_text": "단순 텍스트", "complex_text": "복합 텍스트", "table": "표", "figure": "그림",
              "insufficient": "근거 부족"}
CHUNK_PAGE = re.compile(r"^(D\d{2})-p(\d{3})-")
NUM_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*([^\d\s,.)·]*)")


def load_eval_set(path: Path | None = None) -> dict:
    spec = json.loads(Path(path or EVAL_SET).read_text(encoding="utf-8"))
    bad = [c["case_id"] for c in spec["cases"] if c["type"] not in TYPES]
    if bad:
        raise ValueError(f"알 수 없는 유형: {bad}")
    return spec


def load_table_cases(path: Path | None = None) -> dict[str, dict]:
    p = Path(path or TABLE_CASES)
    return {c["case_id"]: c for c in json.loads(p.read_text(encoding="utf-8"))["cases"]} if p.exists() else {}


def compact(text: str | None) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def page_of(chunk_id: str) -> tuple[str, int] | None:
    m = CHUNK_PAGE.match(chunk_id or "")
    return (m.group(1), int(m.group(2))) if m else None


def pages(items: list[dict]) -> set[tuple[str, int]]:
    return {(e["document_id"], int(e["page"])) for e in items or []}


def ratio(num: int, den: int) -> dict:
    """분모와 함께 기록한다. 분모 0이면 N/A."""
    return {"num": num, "den": den, "value": round(num / den, 3) if den else None}


def fmt_ratio(r: dict | None) -> str:
    if not r or r.get("value") is None:
        return "N/A"
    return f"{r['num']}/{r['den']}"


# ---------------------------------------------------------------- 1단계: 검색 결과 채점
def score_retrieval(case: dict, hits: list, k: int = 3, k_context: int = 5) -> dict:
    """hits: 점수 순 청크 목록(chunk_id·page·document_id·text). 정답 근거 쪽 기준으로 본다.
    Hit@k는 상위 k개, 필수 근거·사실 포함은 모델에 넘길 문맥(상위 k_context개) 기준."""
    gold = pages(case.get("gold_evidence"))
    top = hits[:k_context]
    hit_pages = {(h.document_id, int(h.page)) for h in hits[:k]}
    got = {(h.document_id, int(h.page)) for h in top}
    body = compact(" ".join(h.text for h in top))
    facts = case.get("required_facts") or []
    out = {"hit_at_k": (1 if gold & hit_pages else 0) if gold else None, "k": k, "k_context": k_context,
           "required_evidence": ratio(len(gold & got), len(gold)) if gold else None,
           "facts_in_context": ratio(sum(compact(f) in body for f in facts), len(facts)) if facts else None,
           "top": [{"chunk_id": h.chunk_id, "page": h.page, "gold": (h.document_id, int(h.page)) in gold} for h in top]}
    if case["type"] == "insufficient":
        related = pages(case.get("related_evidence"))
        text = " ".join(h.text for h in top)
        out["related_in_context"] = bool(related & got)
        out["unsupported_value_in_context"] = any(re.search(p, text) for p in case.get("forbidden_patterns", []))
    return out


# ---------------------------------------------------------------- 2단계: 답변 채점(Single-call·Deep Agent 공통)
def is_hold(output: dict, markers: list[str]) -> bool:
    """서버 확정 판단(decision)이 있으면 그것을, 없으면 답변 문장의 보류 표지를 본다.
    에이전트의 HOLD와 단일 호출의 '근거 부족' 응답에 같은 기준을 적용한다."""
    d = (output.get("decision") or "").upper()
    if d:
        return d == "HOLD"
    text = output.get("answer") or ""
    return any(m in text for m in markers)


# ---------------------------------------------------------------- 채점 방식 v2(2026-12-15, v1 전체 실행 뒤에 만든 사후 규칙)
# v1: 답변 전체에서 보류 표지(hold_markers)를 부분 문자열로 찾는다. 값을 모두 답하고 끝에 "예외 조건은 근거 부족"이라고
#     한계를 적어도 답변 전체가 보류가 된다. 실행 전에 고정한 기준이므로 v1은 바꾸지 않고 기본값으로 남긴다.
# v2: 답변 상태를 명시한다 — ANSWER(답변) | PARTIAL(답변했고 일부는 근거 부족) | HOLD(보류).
#     ① 모델이 첫 줄에 선언한 '판단: …'이 있으면 그것을 쓴다(source=declared)
#     ② 없으면 문장 단위 규칙으로 정한다(source=rule). 한계: 질문의 핵심은 못 답하고 주변 사실만 인용한 답도 PARTIAL이
#        될 수 있고, 한계를 먼저 쓴 답·'근거 부족이 아니다' 같은 부정문은 HOLD가 될 수 있다. 그래서 규칙으로 정한 PARTIAL과
#        인용이 있는 HOLD에는 needs_review를 붙여 사람이 확인한다. v2로 실행했는데 선언이 없는 답도 확인 대상이다.
SCORINGS = ("v1", "v2")
STATES = {"답변": "ANSWER", "부분답변": "PARTIAL", "보류": "HOLD"}
DECLARED = re.compile(r"^[\s*_#>\-]*판단[\s*_]*[:\uff1a][\s*_]*(부분\s*답변|답변|보류)(?:입니다)?[\s*_.]*$")
ABSTAIN_V2 = ("찾지 못했", "찾지 못함", "찾을 수 없", "근거에 없", "근거에는 없", "근거가 없")      # v1 표지에 더하는 보류 표현
SENTENCE = re.compile(r"[^\n]+?(?:(?<=[다요음함])[.](?:\*\*)?(?:\s*\[\[[^\]\n]+\]\])*|$)", re.M)


def declared_state(answer: str) -> str | None:
    """첫 줄의 '판단: 답변|부분 답변|보류' 선언. 없거나 형식이 다르면 None(추측하지 않는다)."""
    first = next((ln for ln in (answer or "").splitlines() if ln.strip()), "")
    m = DECLARED.match(first)
    return STATES[re.sub(r"\s+", "", m.group(1))] if m else None


def answer_state(answer: str, markers: list[str]) -> dict:
    """v2 답변 상태: {"state": ANSWER|PARTIAL|HOLD, "source": declared|rule, "needs_review": bool}."""
    state = declared_state(answer)
    if state:
        return {"state": state, "source": "declared", "needs_review": False}
    words = (*markers, *ABSTAIN_V2)
    units = [u.strip() for u in SENTENCE.findall(answer or "") if u.strip(" *-#\t")]
    abstains = [any(w in u for w in words) for u in units]
    if not units or (any(abstains) and (abstains[0] or not any(citations(u) and not a for u, a in zip(units, abstains)))):
        state = "HOLD"            # 첫 문장이 보류(프롬프트의 약속)이거나, 보류 문장 말고 인용된 답이 없다
    else:
        state = "PARTIAL" if any(abstains) else "ANSWER"
    return {"state": state, "source": "rule",
            "needs_review": state == "PARTIAL" or (state == "HOLD" and bool(citations(answer or "")))}


def unit_missing(fact: str, answer: str) -> bool:
    """숫자는 답변에 있는데 그 숫자 뒤 단위가 원문과 다르거나 빠진 경우."""
    m = NUM_UNIT.search(fact)
    if not m or not m.group(2):
        return False
    num, unit = m.group(1), compact(m.group(2))
    for a in NUM_UNIT.finditer(answer or ""):
        if a.group(1) == num and not compact(a.group(2)).startswith(unit[:1]):
            return True
    return False


def score_output(case: dict, output: dict, chunk_text: dict[str, str], markers: list[str],
                 distractor_values: list[str] | None = None) -> dict:
    """output: {system, decision?, proposal_decision?, answer, citations?, usage?, tool_calls?, search_calls?,
    elapsed_s?, approval_wait_s?}. chunk_text: 인용된 chunk_id → 본문(주장별 근거 일치 확인용)."""
    answer = output.get("answer") or ""
    cited = list(dict.fromkeys(output.get("citations") or citations(answer)))
    hold = is_hold(output, markers)
    expected_hold = case["expected_decision"] == "HOLD"
    facts = case.get("required_facts") or []
    in_answer = [f for f in facts if compact(f) in compact(answer)]
    gold = pages(case.get("gold_evidence"))
    ok_pages = gold | pages(case.get("related_evidence"))
    cited_pages = {page_of(c) for c in cited} - {None}
    res = {
        "case_id": case["case_id"], "type": case["type"], "system": output.get("system"),
        "decision": "HOLD" if hold else "ANSWER",
        "proposal_decision": output.get("proposal_decision"),
        "decision_correct": hold == expected_hold,
        "correct_hold": (hold if expected_hold else None),
        "facts": ratio(len(in_answer), len(facts)) if facts and not hold else (ratio(0, len(facts)) if facts else None),
        "required_evidence_cited": ratio(len(gold & cited_pages), len(gold)) if gold else None,
        "citation_accuracy": ratio(sum(page_of(c) in ok_pages for c in cited), len(cited)) if cited else None,
        "claim_support": None,
        "unit_missing": sum(unit_missing(f, answer) for f in facts if f not in in_answer) if facts else None,
        "row_confusion": None,
        "unsupported_claim": None,
    }
    if in_answer and cited:
        body = compact(" ".join(chunk_text.get(c, "") for c in cited))
        res["claim_support"] = ratio(sum(compact(f) in body for f in in_answer), len(in_answer))
    if case["type"] == "table" and distractor_values is not None:
        res["row_confusion"] = int(any(compact(v) in compact(answer) for v in distractor_values)
                                   and not in_answer)
    if case["type"] == "insufficient":
        res["unsupported_claim"] = int(any(re.search(p, answer) for p in case.get("forbidden_patterns", [])))
    for key in ("tool_calls", "search_calls", "elapsed_s", "approval_wait_s", "mode"):
        res[key] = output.get(key)
    res["usage"] = output.get("usage") or {}
    return res


def aggregate(rows: list[dict]) -> dict:
    """시스템별·유형별 합계(분모 포함)."""
    out: dict = {}
    for r in rows:
        g = out.setdefault(r["system"], {})
        for key in ("all", r["type"]):
            a = g.setdefault(key, {"cases": 0, "decision_correct": 0, "facts_num": 0, "facts_den": 0,
                                   "cit_num": 0, "cit_den": 0, "holds_expected": 0, "holds_correct": 0})
            a["cases"] += 1
            a["decision_correct"] += int(r["decision_correct"])
            if r["facts"]:
                a["facts_num"] += r["facts"]["num"]
                a["facts_den"] += r["facts"]["den"]
            if r["citation_accuracy"]:
                a["cit_num"] += r["citation_accuracy"]["num"]
                a["cit_den"] += r["citation_accuracy"]["den"]
            if r["correct_hold"] is not None:
                a["holds_expected"] += 1
                a["holds_correct"] += int(r["correct_hold"])
    return out


def distractors_for(case: dict, table_cases: dict[str, dict]) -> list[str]:
    """표 사례: 같은 열의 다른 행 정답 값(행 혼동 판정용). 평가셋에 고정된 표 사례만 쓴다."""
    ref = table_cases.get(case.get("table_case") or "")
    if not ref:
        return []
    return sorted({c["answer"] for c in table_cases.values()
                   if c["document_id"] == ref["document_id"] and c["column"] == ref["column"]
                   and c["case_id"] != ref["case_id"]})
