"""심화(선택) 해커톤 제출 경로 B: LangChain·LangGraph로 같은 정책의 색인·질의응답 흐름을 만든다.

- lc_ingest: PyPDFLoader + RecursiveCharacterTextSplitter (경로 A와 같은 정규화·개인정보 가림·페이지 경계), A/B 비교
- ingest_graph: 색인 StateGraph(품질 검사·로더 재시도·청크 검증·사람 검토 interrupt·checkpoint 재개, 기본 dry-run)
- query_graph: 질의응답 StateGraph(검색 재시도·근거 검증·인용 검증 → ANSWER/HOLD)
- deep_agents_map: 기존 Deep Agents 구성과의 대응(describe_existing_agent)

경로 A(1교시 TODO로 직접 만든 loader·chunker)는 그대로 두고, 이 패키지는 새 파일로만 추가한다.
langchain-community·langchain-text-splitters는 requirements-advanced.txt로 따로 설치한다(필요한 함수 안에서만 import).
"""
from app.hackathon.deep_agents_map import describe_existing_agent

__all__ = ["describe_existing_agent"]
