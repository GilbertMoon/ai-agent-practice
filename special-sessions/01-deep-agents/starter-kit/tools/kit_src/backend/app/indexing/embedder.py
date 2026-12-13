"""OpenAI Embedding 호출(배치·재시도 상한·벡터 검증·사용량 기록)."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError

from app.config import get_settings

BATCH_SIZE = 64
MAX_ATTEMPTS = 3


@dataclass
class EmbeddingStats:
    calls: int = 0
    inputs: int = 0
    outputs: int = 0
    prompt_tokens: int = 0
    retries: int = 0
    invalid: list = field(default_factory=list)


class EmbeddingError(RuntimeError):
    pass


def validate_vector(vec: list[float], dim: int) -> str | None:
    if len(vec) != dim:
        return f"DIM_{len(vec)}"
    if any(math.isnan(x) or math.isinf(x) for x in vec):
        return "NON_FINITE"
    if math.sqrt(sum(x * x for x in vec)) < 1e-6:
        return "ZERO_VECTOR"
    return None


class Embedder:
    def __init__(self, client: OpenAI | None = None, model: str | None = None, dim: int | None = None):
        s = get_settings()
        self.client = client or OpenAI(api_key=s.openai_api_key, max_retries=0, timeout=60)
        self.model = model or s.embedding_model
        self.dim = dim or s.embedding_dim
        self.stats = EmbeddingStats()

    def _call(self, texts: list[str]) -> list[list[float]]:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
#@@TODO 1-3
                # ─────────────────────────────────────────────────────────────────────
                # [TODO 1-3] 임베딩 API 호출: texts(문자열 목록)를 한 번에 보내 벡터 목록을 받는다.
                #
                # 아래 raise 줄을 지우고 다음 4줄을 쓴다(들여쓰기 16칸, try 블록 안).
                #
                #     r = self.client.embeddings.create(model=self.model, input=texts)
                #     self.stats.calls += 1                                  # 호출 수 기록
                #     self.stats.prompt_tokens += r.usage.prompt_tokens      # 사용 토큰 기록(비용 확인용)
                #     return [d.embedding for d in sorted(r.data, key=lambda d: d.index)]   # 입력 순서대로 정렬
                #
                # 왜 정렬? 응답의 data 순서가 입력 순서와 같다고 가정하지 않고 index로 맞춘다.
                # 확인: .\scripts\check-step.ps1 -Step 1 -Todo 1-3
                # ─────────────────────────────────────────────────────────────────────
                raise NotImplementedError("[TODO 1-3] embedder.py의 Embedder._call에서 임베딩 API를 호출하세요.")
#@@SOLUTION
                # [TODO 1-3] 완료: 배치 임베딩 호출 → 사용량 기록 → index 순 정렬
                r = self.client.embeddings.create(model=self.model, input=texts)
                self.stats.calls += 1
                self.stats.prompt_tokens += r.usage.prompt_tokens
                return [d.embedding for d in sorted(r.data, key=lambda d: d.index)]
#@@END
            except (RateLimitError, APITimeoutError, APIConnectionError):
                if attempt == MAX_ATTEMPTS:
                    raise
                self.stats.retries += 1
                time.sleep(2 ** attempt)
        raise EmbeddingError("unreachable")

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), BATCH_SIZE):
            batch = texts[i:i + BATCH_SIZE]
            vecs = self._call(batch)
            if len(vecs) != len(batch):
                raise EmbeddingError(f"count mismatch {len(vecs)} != {len(batch)}")
            for j, v in enumerate(vecs):
                problem = validate_vector(v, self.dim)
                if problem:
                    self.stats.invalid.append({"index": i + j, "problem": problem})
            self.stats.inputs += len(batch)
            self.stats.outputs += len(vecs)
            out.extend(vecs)
        if self.stats.invalid:
            raise EmbeddingError(f"invalid vectors: {self.stats.invalid[:5]}")
        return out

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]
