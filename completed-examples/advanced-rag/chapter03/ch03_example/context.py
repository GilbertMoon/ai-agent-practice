"""Context Adapter: 검색 후보 → LCEL에 넘길 근거(evidence). 교수자 Reference 구현과 같은 규칙.

- all: 후보 전체 / dedupe: 같은 본문 제거 / budget: 중복 제거 + 문자 120자·2건 예산.
- 순위 순서를 바꾸지 않는다. 제외 이유(DUPLICATE_CONTENT, BUDGET_CHARS, BUDGET_ITEMS)를 기록한다.
- LCEL에는 id/source/page/content/similarity만 넘긴다(출처 provenance는 화면·API 응답용).
- budget 한도(120자·2건)는 Reference가 합성 데이터로 정한 값이다. 실제 PDF 청크(수백 자)에서는 모든 후보가
  BUDGET_CHARS로 빠져 근거 0건 → 답변 보류(NO_EVIDENCE)가 되었다(실제 실측). 한도는 데이터 크기에 맞춰야 한다.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

LCEL_KEYS = ("id", "source", "page", "content", "similarity")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class ContextPolicy:
    name: str
    dedupe: bool
    max_chars: int | None = None
    max_items: int | None = None


POLICIES = {
    "all": ContextPolicy("all", dedupe=False),
    "dedupe": ContextPolicy("dedupe", dedupe=True),
    "budget": ContextPolicy("budget", dedupe=True, max_chars=120, max_items=2),
}


@dataclass
class ContextResult:
    policy: str
    evidence: list[dict]
    excluded: list[dict] = field(default_factory=list)
    chars: int = 0

    def summary(self) -> dict:
        return {"policy": self.policy, "selected": len(self.evidence), "chars": self.chars,
                "excluded": [e["reason"] for e in self.excluded]}


def _norm(text: str) -> str:
    return hashlib.sha256(_SPACE.sub(" ", text).strip().encode("utf-8")).hexdigest()


def build_context(rows: list[dict], policy: ContextPolicy = POLICIES["all"]) -> ContextResult:
    result = ContextResult(policy.name, [])
    seen: set[str] = set()
    for row in rows:
        content = row["content"]
        if policy.dedupe:
            key = _norm(content)
            if key in seen:
                result.excluded.append({"id": row["id"], "reason": "DUPLICATE_CONTENT"})
                continue
            seen.add(key)
        if policy.max_items is not None and len(result.evidence) >= policy.max_items:
            result.excluded.append({"id": row["id"], "reason": "BUDGET_ITEMS"})
            continue
        if policy.max_chars is not None and result.chars + len(content) > policy.max_chars:
            result.excluded.append({"id": row["id"], "reason": "BUDGET_CHARS"})
            continue
        result.evidence.append({k: row[k] for k in LCEL_KEYS})
        result.chars += len(content)
    return result


def compare_policies(rows: list[dict]) -> list[dict]:
    return [build_context(rows, p).summary() for p in POLICIES.values()]
