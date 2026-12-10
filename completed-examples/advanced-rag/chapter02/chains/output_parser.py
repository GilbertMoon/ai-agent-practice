"""Lesson 17.3 — Structured Output 스키마, Output Parser, 출처 검증.

검증은 세 단계로 분리한다.
1. JSON/스키마 검증: PydanticOutputParser + RagAnswer (형식만 확인)
2. 출처 계약 검증: 인용 표기 형식, 본문 인용과 sources의 일치, 모든 ID가 이번 요청의 검색 후보인지 확인
3. 의미적 근거 검증: 답변 내용이 근거와 맞는지 — 자동화하지 않았으므로 항상 NOT_VERIFIED로 표시

출처 계약 (2단계, validate_sources):
- 인정하는 인용 표기는 [출처: id] 또는 [출처: id1, id2] 하나뿐이다. id에는 공백·쉼표·대괄호가 없다.
- 그 밖의 인용처럼 보이는 표기([출처], (출처: x), 출처: x, 【출처: x】, [source: x] 등)와 빈 id는
  MALFORMED_CITATION으로 거부한다. 형식을 추측해 고쳐 쓰지 않는다.
- 인용 표기 밖에 검색 후보 id가 그대로 적혀 있으면 BARE_SOURCE_ID로 거부한다.
- 보류(abstained=true): sources는 빈 목록(스키마 규칙)이고 본문에 인용 표기가 없어야 한다.
- 답변(abstained=false): 본문 인용이 하나 이상 있어야 하고, 본문 인용 id 집합 == sources 집합이어야 한다.
- 중복 정책: 본문에서 같은 id를 여러 문장에 반복 인용하는 것은 허용(집합으로 비교)한다.
  sources 목록 안의 중복은 "답변에 사용한 id 목록" 계약 위반이므로 DUPLICATE_SOURCES로 거부한다.
- 검색 후보에 없는 id가 하나라도 있으면(본문·sources 어느 쪽이든) UNKNOWN_SOURCE가 우선한다.
정규표현식은 정해 둔 표기를 찾는 데만 쓰며, 이 검사는 표기·ID 일관성 검사이지 사실 정확성 검사가 아니다.
"""
import re

from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel, ConfigDict, model_validator

# 인정하는 인용 표기: [출처: id] / [출처: id1, id2]. 대괄호 안 내용은 parse_citations()가 따로 검사한다.
INLINE_SOURCE = re.compile(r"\[출처:([^\[\]]*)\]")
SOURCE_ID = re.compile(r"[^\s,\[\]]+")
# 인정 표기를 제거한 뒤에도 남아 있으면 안 되는 "인용처럼 보이는" 흔적
CITATION_LIKE = re.compile(r"출처\s*[:：]|[\[(【〔]\s*출처|\[\s*sources?\b|\bsources?\s*[:：]", re.IGNORECASE)


class RagAnswer(BaseModel):
    """모델이 반환해야 하는 구조화 응답."""
    model_config = ConfigDict(strict=True, extra="forbid")
    answer: str
    sources: list[str]
    abstained: bool

    @model_validator(mode="after")
    def consistency(self):
        if not self.answer.strip():
            raise ValueError("answer must not be empty")
        if self.abstained == bool(self.sources):
            raise ValueError("sources required for an answer, forbidden for abstention")
        return self


# LCEL 체인의 마지막 단계 (AIMessage → RagAnswer). ```json 코드 블록도 처리한다.
ANSWER_PARSER = PydanticOutputParser(pydantic_object=RagAnswer)


def parse_error_summary(exc: Exception) -> list[dict]:
    """파싱 실패 원인 요약(오류 위치·종류·검증 메시지만). 모델 출력 원문과 입력값은 포함하지 않는다."""
    cause = exc.__cause__ or exc.__context__
    if hasattr(cause, "errors"):
        return [{"loc": ".".join(str(x) for x in e["loc"]) or "<model>", "type": e["type"], "msg": e["msg"]}
                for e in cause.errors()]
    return [{"loc": "<json>", "type": type(cause).__name__ if cause else "unknown", "msg": "not a valid JSON object"}]


class SourceValidationError(ValueError):
    """모델 응답이 출처 계약을 어겼다. reason: UNKNOWN_SOURCE | CITATION_CONTRACT, violations: 위반 코드 목록."""

    def __init__(self, reason: str, violations: list[str]):
        super().__init__(f"{reason}: {', '.join(violations)}")  # 코드만 담는다(모델 원문·ID 미포함)
        self.reason = reason
        self.violations = violations


def parse_citations(text: str) -> tuple[list[str], bool]:
    """본문에서 인정 표기의 id를 순서대로 꺼낸다. 반환: (ids, malformed)."""
    ids, malformed = [], False
    for match in INLINE_SOURCE.finditer(text):
        for part in match.group(1).split(","):
            part = part.strip()
            if not part or not SOURCE_ID.fullmatch(part):
                malformed = True
            else:
                ids.append(part)
    if CITATION_LIKE.search(INLINE_SOURCE.sub(" ", text)):
        malformed = True
    return ids, malformed


def validate_sources(answer: RagAnswer, evidence: list[dict]) -> dict:
    """출처 계약(모듈 설명 참고)을 확인한다. 위반하면 SourceValidationError(사유 코드만)를 던진다."""
    candidates = {row["id"] for row in evidence}
    inline, malformed = parse_citations(answer.answer)
    cited, inline_set = set(answer.sources), set(inline)
    if (cited | inline_set) - candidates:
        raise SourceValidationError("UNKNOWN_SOURCE", ["UNKNOWN_SOURCE_ID"])
    violations = []
    if malformed:
        violations.append("MALFORMED_CITATION")
    if len(answer.sources) != len(cited):
        violations.append("DUPLICATE_SOURCES")
    outside = INLINE_SOURCE.sub(" ", answer.answer)
    if any(cid in outside for cid in candidates):
        violations.append("BARE_SOURCE_ID")
    if answer.abstained:
        if inline:
            violations.append("ABSTAINED_WITH_CITATION")
    elif not inline:
        violations.append("MISSING_INLINE_CITATION")
    else:
        if inline_set - cited:
            violations.append("INLINE_NOT_IN_SOURCES")
        if cited - inline_set:
            violations.append("SOURCES_NOT_CITED_INLINE")
    if violations:
        raise SourceValidationError("CITATION_CONTRACT", violations)
    return {"schema": "PASS", "source_ids": "PASS", "semantic_grounding": "NOT_VERIFIED"}
