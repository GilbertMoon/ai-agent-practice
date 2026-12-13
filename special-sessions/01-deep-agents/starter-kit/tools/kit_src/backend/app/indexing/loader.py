"""PDF 로더: 페이지 단위 텍스트 추출 → 정규화 → 개인정보 제거.

- 원문 보존 정책: 원본 PDF는 corpus_dir에만 두고 DB에는 정규화·개인정보 제거된 텍스트만 저장한다.
- 추출 실패 페이지(이미지 전용 등)는 오류 레코드로 남기고 건너뛴다.
- 개인정보 패턴(주민등록번호, 휴대전화·일반 전화번호, 이메일)은 외부 Embedding/LLM 전송 전에 가린다.
  이름은 가리지 않는다: 공개 공공문서의 사고사례는 이미 '김OO'처럼 비식별 처리되어 있고, 이름 정규식은
  오탐(일반 명사)이 많아 넣지 않았다. 실명이 들어 있는 비공개 문서를 넣는다면 이름 마스킹을 따로 구현해야 한다.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

PII_PATTERNS: dict[str, re.Pattern] = {
    "rrn": re.compile(r"\b\d{6}\s?-\s?[1-4]\d{6}\b"),
    "mobile": re.compile(r"\b01[016789]\s?-?\s?\d{3,4}\s?-?\s?\d{4}\b"),
    "phone": re.compile(r"\b0\d{1,2}\s?-\s?\d{3,4}\s?-\s?\d{4}\b"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
}
PII_TOKEN = {"rrn": "[주민번호]", "mobile": "[전화번호]", "phone": "[전화번호]", "email": "[이메일]"}

_WS = re.compile(r"[ \t 　]+")
_MULTI_NL = re.compile(r"\n{3,}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")   # PDF 추출 시 섞이는 NUL 등 제어 문자


def normalize(text: str) -> str:
    text = _CONTROL.sub(" ", unicodedata.normalize("NFC", text)).replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(_WS.sub(" ", line).strip() for line in text.split("\n"))
    return _MULTI_NL.sub("\n\n", text).strip()


def redact(text: str) -> tuple[str, dict[str, int]]:
    hits: dict[str, int] = {}
    for name, pat in PII_PATTERNS.items():
        text, n = pat.subn(PII_TOKEN[name], text)
        if n:
            hits[name] = hits.get(name, 0) + n
    return text, hits


@dataclass
class PageRecord:
    document_id: str
    page: int
    text: str


@dataclass
class LoadedDocument:
    document_id: str
    path: Path
    pages_total: int
    pages: list[PageRecord] = field(default_factory=list)
    empty_pages: list[int] = field(default_factory=list)
    error_pages: list[dict] = field(default_factory=list)
    pii_hits: dict[str, int] = field(default_factory=dict)

    @property
    def chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


MIN_PAGE_CHARS = 30


def load_pdf(document_id: str, path: Path) -> LoadedDocument:
    reader = PdfReader(str(path))
    doc = LoadedDocument(document_id=document_id, path=path, pages_total=len(reader.pages))
#@@TODO 1-1
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 1-1] 문서 로딩: 페이지마다 텍스트를 꺼내 정리한 뒤 doc.pages에 담는다.
    #
    # 아래 raise 줄을 지우고, 그 자리에 다음 코드를 그대로 쓴다(들여쓰기 4칸).
    #
    #     for i, page in enumerate(reader.pages, 1):          # 페이지 번호는 1부터
    #         try:
    #             raw = page.extract_text() or ""
    #         except Exception as exc:  # noqa: BLE001 — 손상 페이지는 기록만 하고 건너뛴다
    #             doc.error_pages.append({"page": i, "error": type(exc).__name__})
    #             continue
    #         text, hits = redact(normalize(raw))             # 정규화 → 개인정보 가림
    #         for k, v in hits.items():
    #             doc.pii_hits[k] = doc.pii_hits.get(k, 0) + v
    #         if len(text) < MIN_PAGE_CHARS:                  # 거의 빈 페이지(이미지 전용 등)
    #             doc.empty_pages.append(i)
    #             continue
    #         doc.pages.append(PageRecord(document_id, i, text))
    #
    # 확인: .\scripts\check-step.ps1 -Step 1 -Todo 1-1
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 1-1] loader.py의 load_pdf 페이지 반복문을 구현하세요.")
#@@SOLUTION
    # [TODO 1-1] 완료: 페이지마다 텍스트 추출 → 정규화 → 개인정보 가림 → 짧은 페이지 제외
    for i, page in enumerate(reader.pages, 1):
        try:
            raw = page.extract_text() or ""
        except Exception as exc:  # noqa: BLE001 — 손상 페이지는 오류 레코드로 남긴다
            doc.error_pages.append({"page": i, "error": type(exc).__name__})
            continue
        text, hits = redact(normalize(raw))
        for k, v in hits.items():
            doc.pii_hits[k] = doc.pii_hits.get(k, 0) + v
        if len(text) < MIN_PAGE_CHARS:
            doc.empty_pages.append(i)
            continue
        doc.pages.append(PageRecord(document_id, i, text))
#@@END
    return doc
