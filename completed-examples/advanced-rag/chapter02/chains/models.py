"""Lesson 17.1 / 17.3 — Chat Model 구성.

두 종류의 모델이 같은 Runnable 계약(ChatPromptValue → AIMessage)을 지킨다.
- fixture_chat_model: 외부 호출 0회. 규칙 기반 가상 응답(교육·테스트용)
- create_openai_chat_model: 승인된 LIVE 경로에서만 생성. ChatOpenAI (재시도 0, 시간 제한, 출력 토큰 상한)
"""
import json
import os
import re

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

LIVE_TIMEOUT_EMBED_S, LIVE_TIMEOUT_DB_S, LIVE_TIMEOUT_CHAT_S = 15, 15, 20
WORD = re.compile(r"[가-힣A-Za-z0-9]{2,}")


def chat_max_tokens() -> int:
    """CHAT_MAX_TOKENS (기본 800, 허용 1..4000). Starter Kit와 같은 규칙."""
    raw = os.getenv("CHAT_MAX_TOKENS", "").strip()
    try:
        value = int(raw) if raw else 800
    except ValueError:
        return 800
    return min(max(value, 1), 4000)


def counted_client(counts: dict, name: str, timeout: float):
    """실제로 보낸 HTTP 요청 수를 세는 httpx 클라이언트 (transport 재시도 0)."""
    import httpx
    counts.setdefault(name, 0)

    def hook(request):
        counts[name] += 1
    return httpx.Client(timeout=httpx.Timeout(timeout), transport=httpx.HTTPTransport(retries=0),
                        event_hooks={"request": [hook]})


def _question_and_evidence(prompt_value) -> tuple[str, list]:
    """프롬프트의 마지막 human 메시지(JSON)에서 질문과 근거를 꺼낸다."""
    data = json.loads(prompt_value.to_messages()[-1].content)
    return data["question"], data["evidence"]


def fixture_rule(question: str, evidence: list) -> dict:
    """가상 모델 규칙: 질문 단어와 가장 많이 겹치는 근거의 첫 문장을 인용한다.

    근거 본문은 데이터로만 다루므로, 본문에 적힌 '지시'는 실행되지 않는다(문장 인용만 함).
    """
    words = set(WORD.findall(question))
    best, best_score = None, 0
    for row in evidence:
        score = len(words & set(WORD.findall(row["content"])))
        if score > best_score:
            best, best_score = row, score
    if best is None:
        return {"answer": "제공된 근거에서 질문에 답할 내용을 찾지 못해 답변을 보류합니다.", "sources": [], "abstained": True}
    sentence = re.split(r"(?<=[.!?])\s", best["content"].strip(), maxsplit=1)[0]
    return {"answer": f"{sentence} [출처: {best['id']}]", "sources": [best["id"]], "abstained": False}


def fixture_chat_model(prompt_value) -> AIMessage:
    """FIXTURE 모델: Chat Model과 같은 입력(ChatPromptValue)을 받아 AIMessage(JSON 문자열)를 돌려준다."""
    question, evidence = _question_and_evidence(prompt_value)
    return AIMessage(content=json.dumps(fixture_rule(question, evidence), ensure_ascii=False))


def fixture_alt_chat_model(prompt_value) -> AIMessage:
    """어댑터 교체 실습용 두 번째 가상 모델. 같은 계약, 다른 출력 형식(```json 코드 블록)."""
    question, evidence = _question_and_evidence(prompt_value)
    return AIMessage(content="```json\n" + json.dumps(fixture_rule(question, evidence), ensure_ascii=False) + "\n```")


FIXTURE_MODEL = RunnableLambda(fixture_chat_model, name="FixtureChatModel")
FIXTURE_ALT_MODEL = RunnableLambda(fixture_alt_chat_model, name="FixtureAltChatModel")


def create_openai_chat_model(http_counts: dict):
    """LIVE 전용 ChatOpenAI. 모델명은 서버 환경변수 CHAT_MODEL만 사용하고 다른 모델로 fallback 하지 않는다."""
    from langchain_openai import ChatOpenAI
    model_name = os.getenv("CHAT_MODEL", "").strip()
    if not model_name:
        raise RuntimeError("CHAT_MODEL is not configured")
    return ChatOpenAI(model=model_name, timeout=LIVE_TIMEOUT_CHAT_S, max_retries=0, max_tokens=chat_max_tokens(),
                      http_client=counted_client(http_counts, "llm", LIVE_TIMEOUT_CHAT_S))
