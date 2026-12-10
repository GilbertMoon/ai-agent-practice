"""Lesson 17.3 — 모델 어댑터와 호출 기록.

select_chat_model(): 실행 모드에 맞는 모델을 고른다. 모든 모델은 같은 계약(ChatPromptValue → AIMessage)을
지키므로 체인 코드(rag_chain.py)는 바뀌지 않는다. 실패해도 다른 모델로 자동 fallback 하지 않는다.
ModelCallRecorder: LangChain 콜백으로 실제 Chat Model 호출 횟수·usage·finish_reason을 기록한다.
"""
from langchain_core.callbacks import BaseCallbackHandler

from chains.models import FIXTURE_ALT_MODEL, FIXTURE_MODEL, create_openai_chat_model

MODEL_KINDS = ("fixture", "fixture-alt", "openai")


def select_chat_model(kind: str, http_counts: dict):
    """kind: fixture | fixture-alt (외부 호출 0) | openai (승인된 LIVE 전용)."""
    if kind == "fixture":
        return FIXTURE_MODEL
    if kind == "fixture-alt":
        return FIXTURE_ALT_MODEL
    if kind == "openai":
        return create_openai_chat_model(http_counts)
    raise ValueError(f"unknown model kind: {kind}")


class ModelCallRecorder(BaseCallbackHandler):
    """Chat Model 시작/종료 이벤트에서 호출 수와 사용량만 기록한다(프롬프트·답변 원문은 저장하지 않음)."""

    def __init__(self):
        self.chat_model_calls = 0
        self.usage = {}
        self.finish_reason = None

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self.chat_model_calls += 1

    def on_llm_end(self, response, **kwargs):
        try:
            message = response.generations[0][0].message
        except (AttributeError, IndexError):
            return
        meta = getattr(message, "usage_metadata", None) or {}
        details = meta.get("output_token_details") or {}
        self.usage = {"input_tokens": meta.get("input_tokens"), "output_tokens": meta.get("output_tokens"),
                      "reasoning_tokens": details.get("reasoning")}
        rmeta = getattr(message, "response_metadata", None) or {}
        finish = rmeta.get("finish_reason") or rmeta.get("status")
        self.finish_reason = finish if isinstance(finish, str) else None
