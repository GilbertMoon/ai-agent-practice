"""Chapter 02 Reference Implementation — FastAPI 서버.

질문 처리 흐름 (query 함수 안에서 위에서 아래로 순서대로 호출):
  입력 검증(Query) → LIVE 승인·인증·요청 한도(check_live_access) → 질문 유형 분류(route)
  → 기존 RAG 검색(retrieve) → 모델 선택(select_chat_model)
  → LCEL chain.invoke() + 출처 검증(generate_answer) → JSON 응답(build_response)

LangGraph(StateGraph, graph.invoke)는 Chapter 05에서 배우므로 이 Chapter에서는 사용하지 않는다.
Starter Kit은 법령/예방 두 그래프 노드가 같은 함수를 실행했지만, 여기서는 route() 결과를
프롬프트에 넣을 데이터(role)로만 전달한다. 기존 API 계약(mode/route/answer/sources/usage)은 유지하고
abstained/cited_ids/validation/chain 필드만 추가했다.
"""
import logging
import os
import re
import secrets
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

if os.getenv("CH02_SKIP_DOTENV") != "1":
    load_dotenv(ROOT / ".env")  # override=False: 프로세스 환경변수가 .env보다 우선
# 서버 질의응답은 실제 질문·문서를 다루므로 LangSmith 자동 추적을 항상 끈다(B4는 별도 합성 스크립트).
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from fastapi import FastAPI, Header, HTTPException, Request  # noqa: E402
from pydantic import BaseModel, Field, field_validator, model_validator  # noqa: E402

from chains.adapters import ModelCallRecorder, select_chat_model  # noqa: E402
from chains.lab import run_modes_async  # noqa: E402
from chains.rag_chain import generate_answer  # noqa: E402
from retrieval.retriever import retrieve  # noqa: E402

log = logging.getLogger("ch02_reference")
app = FastAPI(title="Advanced RAG Chapter 02 Reference")

INVISIBLE = "​‌‍⁠﻿"
_live_lock = threading.Lock()
_live_admitted = 0


@app.middleware("http")
async def utf8_json(request: Request, call_next):
    """JSON 응답에 charset을 명시해 Windows PowerShell 5.1에서도 한글이 깨지지 않게 한다."""
    response = await call_next(request)
    if response.headers.get("content-type") == "application/json":
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


class Query(BaseModel):
    """POST /api/query 요청 본문. live/fixture를 생략하면 기존 MOCK 계약과 같다."""
    question: str = Field(min_length=1, max_length=1000)
    live: bool = False
    fixture: bool = False

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip().strip(INVISIBLE).strip():
            raise ValueError("question must contain visible characters")
        return v

    @model_validator(mode="after")
    def one_mode(self):
        if self.live and self.fixture:
            raise ValueError("live and fixture cannot both be true")
        return self


# ---- 라우팅: Starter Kit의 단어 규칙 그대로 (교육용, 분류기 아님) ----
REGULATION_PREFIXES = ("법령", "법규", "법률", "법적", "시행령", "시행규칙", "고시", "규정", "규칙", "기준", "조항")
METHOD_SUFFIXES = ("방법", "기법", "해법", "용법", "요법", "공법", "수법", "비법", "문법", "작법")
LAW_TOKEN = re.compile(r"^(.*법)(?:상의|에서|으로|상|에|의|은|는|이|을|를|과|와|도)?$")


def is_regulation(question: str) -> bool:
    for token in re.findall(r"[가-힣A-Za-z0-9]+", question):
        if token.startswith(REGULATION_PREFIXES):
            return True
        m = LAW_TOKEN.match(token)
        if m and not m.group(1).endswith(METHOD_SUFFIXES):
            return True
    return False


def route(question: str) -> str:
    """질문 유형 분류: regulation(법령) 또는 prevention(예방). 결과는 프롬프트의 role 값으로만 쓰인다."""
    return "regulation" if is_regulation(question) else "prevention"


# ---- LIVE 승인·인증·요청 한도 ----
def take_live_slot() -> bool:
    """LIVE_MAX_REQUESTS 안이면 True. 잘못된 값은 0으로 보고 차단(fail closed). 실패한 요청도 한 칸을 쓴다.

    주의: 이 카운터는 서버 프로세스(서버리스 인스턴스) 하나의 메모리 값이다. 재시작·콜드 스타트마다 0으로
    돌아가고 여러 인스턴스가 따로 센다. 따라서 전체 비용 상한(전역 예산)이 아니다. 전역 상한은 이 장 범위 밖이며,
    배포 환경에서는 LIVE 자체를 끄는 것이 기본이다(README §13 운영 통제).
    """
    global _live_admitted
    raw = os.getenv("LIVE_MAX_REQUESTS", "").strip()
    with _live_lock:
        try:
            limit = max(int(raw), 0)
        except ValueError:
            limit = 0
        if _live_admitted >= limit:
            return False
        _live_admitted += 1
        return True


def check_live_access(authorization: str) -> None:
    """LIVE_ENABLED=1, Bearer POC_TOKEN 일치, 한도 설정, 요청 한도 순서로 확인한다. 외부 호출 전에 실행된다."""
    token = os.getenv("POC_TOKEN", "")
    if os.getenv("LIVE_ENABLED") != "1" or not token or not secrets.compare_digest(
            authorization.encode("utf-8"), ("Bearer " + token).encode("utf-8")):
        raise HTTPException(403, "Live disabled or unauthorized")
    if not os.getenv("LIVE_MAX_REQUESTS", "").strip():
        # 한도가 비어 있으면 무제한으로 보지 않고 차단한다(CH02-SEC-001: 공란 fail closed)
        raise HTTPException(403, "LIVE request cap (LIVE_MAX_REQUESTS) is not configured")
    if not take_live_slot():
        raise HTTPException(429, "LIVE request limit for this process reached (LIVE_MAX_REQUESTS)")


def build_response(mode: str, question_type: str, evidence: list, result: dict, recorder, counts: dict) -> dict:
    """기존 응답 계약(mode/route/answer/sources/usage) + Chapter 02 추가 필드."""
    usage = {"embedding_calls": counts.get("embedding", 0), "llm_calls": recorder.chat_model_calls}
    if mode != "MOCK":
        usage.update({"http_requests": dict(counts), "fixture_model": mode == "FIXTURE",
                      "chain_invoked": result["chain_invoked"]})
    if mode == "LIVE" and recorder.chat_model_calls:
        from chains.models import chat_max_tokens
        usage.update({**recorder.usage, "finish_reason": recorder.finish_reason,
                      "max_output_tokens": chat_max_tokens()})
    validation = result["validation"]
    if validation.get("reason") == "OUTPUT_INVALID":
        # 형식 실패 진단: "length"면 출력 토큰 상한에서 잘린 것, "stop"이면 모델이 끝까지 쓴 출력이 스키마를 위반한 것
        validation = {**validation, "model_finish_reason": recorder.finish_reason}
    cited = set(result["cited_ids"])
    return {
        "mode": mode, "route": question_type, "answer": result["answer"],
        "sources": [{"id": r["id"], "source": r["source"], "page": r["page"], "similarity": r.get("similarity"),
                     "cited": r["id"] in cited} for r in evidence],
        "usage": usage,
        "abstained": result["abstained"], "cited_ids": result["cited_ids"], "validation": validation,
        "chain": "lcel" if result["chain_invoked"] else "not_invoked",
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "chapter02-reference"}


@app.post("/api/query")
def query(body: Query, authorization: str = Header(default="")):
    mode = "LIVE" if body.live else "FIXTURE" if body.fixture else "MOCK"
    if mode == "LIVE":
        check_live_access(authorization)
    http_counts: dict = {}          # 실제로 보낸 임베딩·LLM HTTP 요청 수 (httpx 훅이 채움)
    recorder = ModelCallRecorder()  # 실제 Chat Model 호출 수·usage (LangChain 콜백이 채움)
    try:
        question_type = route(body.question)                          # ① 질문 유형 분류
        evidence = retrieve(body.question, mode, http_counts)         # ② 기존 RAG 검색 (MOCK이면 [])
        model = None
        if evidence:                                                  # ③ 근거가 있을 때만 모델 준비
            model = select_chat_model("openai" if mode == "LIVE" else "fixture", http_counts)
        result = generate_answer(body.question, question_type, evidence, model,
                                 callbacks=[recorder])                # ④ chain.invoke() + 출처 검증
        return build_response(mode, question_type, evidence, result, recorder, http_counts)  # ⑤ JSON 응답
    except Exception as exc:
        trace_id = uuid.uuid4().hex
        # 예외 메시지에는 키 조각·질문·문서 원문이 섞일 수 있으므로 오류 종류와 코드 위치만 기록한다.
        tb = exc.__traceback__
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        where = f"{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}" if tb else "unknown"
        log.error("trace=%s status=ERROR mode=%s error_type=%s where=%s", trace_id, mode, type(exc).__name__, where)
        raise HTTPException(503, f"Execution failed; inspect protected server logs (trace_id={trace_id})",
                            headers={"X-Trace-Id": trace_id})


@app.post("/api/lab/modes")
async def lab_modes():
    """17.4 교육용: 합성 입력으로 invoke/batch/ainvoke/stream 비교 (FIXTURE 전용, 외부 호출 0)."""
    return await run_modes_async()
