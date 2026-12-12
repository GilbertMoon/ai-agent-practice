"""강의안 비교 실습 파일(ch04_strategy_lab.py)을 경로로 불러와 검색 백엔드로 쓴다. 파일은 고치지 않는다.

- 위치: 저장소 루트/book/lessons/advanced-rag/chapter04/ch04_strategy_lab.py
  (저장소 루트는 이 파일 위치에서 찾는다. 다른 위치의 파일을 쓰려면 환경변수 CH04_STRATEGY_LAB_PATH)
- 검색 전 필터: 실습 파일의 allowed(d, role) — 활성 판(active=True)이고 역할이 같은 문서만 검색 대상이다.
  역할은 실행기가 정한다(기본 worker). Agent는 역할·필터를 바꿀 수 없다.
- 전략: bm25 = 실습 파일 keyword 프로필, vector = baseline 프로필, hybrid = advanced 프로필
  (원 질문·재작성 질문의 vector·bm25 4개 순위 → RRF → 재정렬). 실습 파일의 search()와 같은 결과가 나온다.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]          # .../completed-examples/advanced-rag/chapter04/ch04_deep_agents → 저장소 루트
LAB_PATH = ROOT / "book" / "lessons" / "advanced-rag" / "chapter04" / "ch04_strategy_lab.py"
_LAB = None


def lab_path() -> Path:
    override = os.environ.get("CH04_STRATEGY_LAB_PATH")
    return Path(override) if override else LAB_PATH


def load_lab():
    """ch04_strategy_lab.py를 모듈로 불러온다(한 번만). 파일이 없으면 위치를 알려 주는 오류를 낸다."""
    global _LAB
    if _LAB is None:
        path = lab_path()
        if not path.is_file():
            raise FileNotFoundError(f"비교 실습 파일이 없습니다: {path} (강의안 STEP 01-A로 만들거나 CH04_STRATEGY_LAB_PATH 지정)")
        spec = importlib.util.spec_from_file_location("ch04_strategy_lab", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LAB = module
    return _LAB


class LabBackend:
    """실습 파일 함수로 검색한다. 검색 전에 권한·활성 판 필터를 적용한다."""

    def __init__(self, role: str = "worker"):
        self.lab = load_lab()
        self.role = role

    def pool(self) -> list[dict]:
        return [d for d in self.lab.DOCS if self.lab.allowed(d, self.role)]

    @property
    def prefilter_excluded(self) -> list[str]:
        return [d["id"] for d in self.lab.DOCS if not self.lab.allowed(d, self.role)]

    def bm25(self, query: str) -> list[dict]:
        return self.lab.bm25(query, self.pool())

    def vector(self, query: str) -> list[dict]:
        return self.lab.vector(query, self.pool())

    def hybrid(self, query: str) -> list[dict]:
        pool, sq = self.pool(), self.lab.rewrite(query)
        hits = self.lab.rrf([self.lab.vector(query, pool), self.lab.bm25(query, pool),
                             self.lab.vector(sq, pool), self.lab.bm25(sq, pool)])
        return self.lab.rerank(sq, hits)

    def verify(self, question: str, rows: list[dict]) -> dict:
        return self.lab.verify(question, rows)
