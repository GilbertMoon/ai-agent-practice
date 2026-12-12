"""LIVE(실제 모델) 연결 — 기본으로 꺼져 있다. 학생 실습에서는 실행하지 않는다(교수자 승인·비용 발생).

켜는 조건(모두 필요)
1) CLI에 --live 플래그
2) 환경변수 CH04_DEEP_LIVE=1
3) 환경변수 CH04_DEEP_LIVE_MODEL=<교수자가 승인한 모델 이름>   (코드에 모델 이름을 적어 두지 않는다)
4) 환경변수 OPENAI_API_KEY(값은 출력·기록하지 않는다)
하나라도 없으면 LiveDisabled를 내고 모델 객체를 만들지 않는다.

만들 때는 Responses API를 쓴다(langchain_openai.ChatOpenAI(..., use_responses_api=True)).
교수자 시연(T3 사례 A)에서 Chat Completions + Tool Calling + Reasoning 조합이 HTTP 400으로 실패한 뒤 바꾼 설정이다.
재시도 0회(max_retries=0): 400 같은 요청 형식 오류는 반복해도 같은 결과이기 때문이다.
langchain_openai는 이 함수 안에서만 import한다. 기본(FIXTURE) 실행은 이 모듈의 함수를 부르지 않는다.
"""
from __future__ import annotations

import os

LIVE_ENV_FLAG = "CH04_DEEP_LIVE"
LIVE_MODEL_ENV = "CH04_DEEP_LIVE_MODEL"
LIVE_TIMEOUT_SECONDS = 60


class LiveDisabled(RuntimeError):
    """LIVE 조건이 갖춰지지 않았다(정상: 기본값은 꺼짐)."""


def live_status(cli_flag: bool, env=None) -> dict:
    """LIVE 조건 점검 결과(값은 담지 않는다). 모두 True여야 LIVE를 만들 수 있다."""
    env = os.environ if env is None else env
    return {"cli_flag": bool(cli_flag), "env_flag": env.get(LIVE_ENV_FLAG) == "1",
            "model_env_set": bool(env.get(LIVE_MODEL_ENV)), "api_key_set": bool(env.get("OPENAI_API_KEY"))}


def build_live_model(cli_flag: bool, env=None):
    """두 플래그와 모델 환경변수가 모두 있을 때만 Responses API Chat Model을 만든다. 호출(요청)은 하지 않는다."""
    env = os.environ if env is None else env
    status = live_status(cli_flag, env)
    missing = [k for k, ok in status.items() if not ok]
    if missing:
        raise LiveDisabled("LIVE 꺼짐: 조건 부족 " + ", ".join(missing))
    from langchain_openai import ChatOpenAI          # LIVE를 켤 때만 import

    return ChatOpenAI(model=env[LIVE_MODEL_ENV], api_key=env["OPENAI_API_KEY"], use_responses_api=True,
                      max_retries=0, timeout=LIVE_TIMEOUT_SECONDS)
