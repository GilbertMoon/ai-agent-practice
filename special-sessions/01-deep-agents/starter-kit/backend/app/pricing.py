"""(선택 확장) 모델 단가표와 호출 비용 추정. 추정값이다 — 청구 금액은 각 공급자 콘솔에서 확인한다.

기준일 2026-12-14, 공식 문서에서 확인(표준 처리, 배치·Flex·캐시 할인 제외, USD / 100만 토큰):
- OpenAI: https://developers.openai.com/api/docs/models , https://developers.openai.com/api/docs/pricing
- Anthropic: https://platform.claude.com/docs/en/models/overview , https://platform.claude.com/docs/en/about-claude/pricing
가격은 바뀔 수 있다. 수업·제출 전에 위 문서에서 다시 확인하고 PRICES_CHECKED_AT을 갱신한다.

주의
- Claude Haiku 5.5는 100K 토큰 초과 프롬프트에 더 높은 단가(입력 0.50/출력 2.50)가 적용된다. 여기서는 호출별
  입력 토큰으로 구간을 나눌 수 없어 기본 구간 단가로 추정한다(긴 프롬프트면 과소 추정 → 표에 표시).
- GPT 계열도 272K 초과 장문 구간 단가가 따로 있다(SafetyMate 실습 호출은 해당 없음).
- 캐시 입력 할인은 반영하지 않는다(보수적으로 높게 추정). 재시도 호출도 호출 수·토큰에 그대로 포함된다.
"""
from __future__ import annotations

PRICES_CHECKED_AT = "2026-12-14"
# 모델 ID → (입력, 출력) USD / 1M tokens
PRICES: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.3-astra": (8.00, 40.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-fable-5-2": (8.00, 40.00),
}
EMBEDDING_PRICES: dict[str, float] = {"text-embedding-3-small": 0.02}   # 입력만, USD / 1M tokens


def _price(model: str) -> tuple[float, float] | None:
    if model in PRICES:
        return PRICES[model]
    # 응답의 모델명에 날짜 접미사가 붙는 경우(예: gpt-6-luna-2026-05-18) 앞부분으로 찾는다
    for k, v in PRICES.items():
        if model.startswith(k + "-"):
            return v
    return None


def call_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    p = _price(model)
    if p is None:
        return None
    return round(input_tokens / 1e6 * p[0] + output_tokens / 1e6 * p[1], 6)


def estimate(by_model: dict) -> dict:
    """Budget.summary()['by_model'] → 모델별·합계 비용 추정. 단가표에 없는 모델은 N/A(0으로 계산하지 않음)."""
    rows, total, unknown = [], 0.0, []
    for model, u in (by_model or {}).items():
        c = call_cost(model, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0)))
        rows.append({"model": model, "calls": u.get("calls", 0), "input_tokens": u.get("input_tokens", 0),
                     "output_tokens": u.get("output_tokens", 0), "usd": c if c is not None else "N/A"})
        if c is None:
            unknown.append(model)
        else:
            total += c
    return {"rows": rows, "total_usd": round(total, 6) if not unknown else "N/A",
            "known_total_usd": round(total, 6), "unknown_models": unknown, "prices_checked_at": PRICES_CHECKED_AT,
            "note": "추정값(표준 단가·캐시 할인 미반영). 실제 청구는 공급자 콘솔 확인"}
