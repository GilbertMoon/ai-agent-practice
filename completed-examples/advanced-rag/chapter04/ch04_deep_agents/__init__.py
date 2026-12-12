"""Advanced RAG Chapter 04 Deep Agents 학생 실습(공식 deepagents 0.7.49 + FIXTURE 대본 모델, 외부 호출 0).

- 모델은 실제 LLM이 아니라 정해진 대본대로 Tool을 부르는 FIXTURE 대본 모델이다(fixture_model.py).
- 문서는 강의안 비교 실습 파일 ch04_strategy_lab.py의 교육용 합성 문서 11개다(lab.py가 경로로 불러온다).
- LIVE(실제 모델)는 기본으로 꺼져 있다(live.py). --live 플래그와 환경변수가 모두 있어야만 만든다.
"""
import os

# 이 패키지를 import하는 순간부터 Trace 전송을 끈다(LangSmith 호출 0).
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
