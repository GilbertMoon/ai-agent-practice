"""페이지 경계를 지키는 문단 기반 Chunker.

설정 근거(D04 문서에 기록)
- CHUNK_CHARS=800: 한국어 기준 약 400~550 토큰. 안전 규정 1~3개 조항/문단이 한 청크에 들어가며,
  text-embedding-3-small 입력 한도(8191 토큰)보다 충분히 작다.
- OVERLAP_CHARS=120: 문단이 청크 경계에서 잘릴 때 앞 문맥(조항 제목 등)을 이어 준다.
- 페이지를 넘지 않는다: 인용 시 (document_id, page)를 정확히 가리키기 위함.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.indexing.loader import PageRecord

CHUNK_CHARS = 800
OVERLAP_CHARS = 120
_SENT = re.compile(r"(?<=[.!?。다요])\s+")


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    page: int
    ordinal: int
    text: str
    content_hash: str


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _pieces(text: str) -> list[str]:
    """문단 → (너무 길면) 문장 → (그래도 길면) 고정 길이 순으로 나눈다."""
    out: list[str] = []
    for para in (p.strip() for p in text.split("\n\n")):
        if not para:
            continue
        if len(para) <= CHUNK_CHARS:
            out.append(para)
            continue
        for sent in _SENT.split(para):
            while len(sent) > CHUNK_CHARS:
                out.append(sent[:CHUNK_CHARS])
                sent = sent[CHUNK_CHARS - OVERLAP_CHARS:]
            if sent.strip():
                out.append(sent.strip())
    return out


def chunk_page(page: PageRecord) -> list[Chunk]:
    chunks: list[str] = []
    buf = ""
    for piece in _pieces(page.text):
        candidate = f"{buf}\n\n{piece}" if buf else piece
        if len(candidate) <= CHUNK_CHARS:
            buf = candidate
            continue
        if buf:
            chunks.append(buf)
            tail = buf[-OVERLAP_CHARS:]
            buf = f"{tail}\n\n{piece}" if len(tail) + len(piece) + 2 <= CHUNK_CHARS else piece
        else:
            buf = piece
    if buf:
        chunks.append(buf)
    # [TODO 1-2] 완료: chunk_id = 문서ID-p쪽-c순번, 페이지·순번·해시를 메타데이터로 붙인다
    return [Chunk(chunk_id=f"{page.document_id}-p{page.page:03d}-c{i:02d}", document_id=page.document_id,
                  page=page.page, ordinal=i, text=t, content_hash=content_hash(t))
            for i, t in enumerate(chunks)]
