"""페이지 Document → 청크 Document, 고정 창과 RecursiveCharacterTextSplitter 비교, chunk_id.

교수자 Reference 구현의 청킹 규칙을 따른다.
- 페이지 단위로 나누므로 청크는 페이지를 넘지 않는다(page_start = page_end = page).
- start_index는 그 페이지 텍스트 안의 문자 위치다. page_text[start:start+len(content)] == content를 검사한다.
- chunk_id = <문서 sha256>:<h32>. h32는 [version, parser, parser_version, splitter_config_id, page, start_index,
  content_sha256]를 JSON으로 만든 뒤 SHA-256 앞 32자리다. 같은 내용이라도 설정·버전이 바뀌면 ID가 바뀐다.
- 길이 함수는 문자 수(len)다. 문자 수는 토큰 수가 아니다.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ch03_example import fixtures

SEPARATORS = ("\n\n", "\n", " ", "")
CHUNK_ID = re.compile(r"^[0-9a-f]{64}:[0-9a-f]{32}$")
# 합성 '파서' 이름. 실제 Reference는 pypdf 또는 pypdfium2와 그 버전을 기록한다.
PARSER, PARSER_VERSION = "synthetic-text", "1"


class ChunkError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}{': ' + detail if detail else ''}")
        self.code = code


@dataclass(frozen=True)
class SplitterConfig:
    chunk_size: int
    chunk_overlap: int

    def __post_init__(self):
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError("require 0 <= chunk_overlap < chunk_size")

    @property
    def config_id(self) -> str:
        return f"rcts:size={self.chunk_size}:overlap={self.chunk_overlap}:len=char"

    def build(self) -> RecursiveCharacterTextSplitter:
        return RecursiveCharacterTextSplitter(chunk_size=self.chunk_size, chunk_overlap=self.chunk_overlap,
                                              separators=list(SEPARATORS), length_function=len,
                                              keep_separator=True, add_start_index=True, strip_whitespace=True)


# 예제 기본 설정. 합성 페이지가 짧아(100~330자) 실제 설정 1000/200을 그대로 쓰면 차이가 보이지 않는다.
# 실제 Reference의 선택(1000/200)은 실제 PDF 코퍼스용이며, 모든 RAG에 최적이라는 뜻이 아니다.
DEFAULT_CONFIG = SplitterConfig(200, 40)
SMALL_CONFIG = SplitterConfig(140, 20)


def page_documents(doc: dict, version: int = 1) -> list[Document]:
    """Loader 단계의 결과 모양: 페이지마다 Document 하나(page_content = 페이지 텍스트, metadata = 출처)."""
    sha = fixtures.document_sha256(doc)
    return [Document(page_content=text, metadata={
        "document_key": doc["document_key"], "source": doc["source"], "page": page,
        "sha256": sha, "parser": PARSER, "parser_version": PARSER_VERSION, "version": version,
        "source_version_label": doc["source_version_label"]}) for page, text in sorted(doc["pages"].items())]


def content_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_chunk_id(sha256: str, version: int, parser: str, parser_version: str, splitter_config_id: str,
                  page: int, start_index: int, content_digest: str) -> str:
    payload = json.dumps([version, parser, parser_version, splitter_config_id, page, start_index, content_digest],
                         ensure_ascii=False, separators=(",", ":"))
    return f"{sha256}:{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:32]}"


def split_documents(page_docs: list[Document], config: SplitterConfig = DEFAULT_CONFIG) -> list[Document]:
    """페이지 Document를 RCTS로 나누고 위치·ID를 검사한다. 위반하면 ChunkError."""
    splitter = config.build()
    chunks, seen = [], set()
    for doc in page_docs:
        md, page_text = doc.metadata, doc.page_content
        for piece in splitter.split_documents([doc]):
            text, start = piece.page_content, piece.metadata.get("start_index")
            if not text.strip():
                raise ChunkError("EMPTY_CHUNK", f"page {md['page']}")
            if not isinstance(start, int) or start < 0 or page_text[start:start + len(text)] != text:
                raise ChunkError("START_INDEX_MISMATCH", f"page {md['page']} start {start}")
            digest = content_sha256(text)
            cid = make_chunk_id(md["sha256"], md["version"], md["parser"], md["parser_version"], config.config_id,
                                md["page"], start, digest)
            if cid in seen:
                raise ChunkError("DUPLICATE_CHUNK_ID", cid)
            seen.add(cid)
            chunks.append(Document(id=cid, page_content=text, metadata={
                **md, "doc_id": f"{md['document_key']}@v{md['version']}", "page_start": md["page"],
                "page_end": md["page"], "start_index": start, "splitter_config_id": config.config_id,
                "content_sha256": digest, "chunk_id": cid}))
    for c in chunks:
        if not CHUNK_ID.match(c.metadata["chunk_id"]) or not c.metadata["chunk_id"].startswith(c.metadata["sha256"]):
            raise ChunkError("INVALID_CHUNK_ID", c.metadata["chunk_id"])
    return chunks


def fixed_window(doc: dict, size: int = 200, step: int = 160) -> list[dict]:
    """비교 기준: Starter Kit의 기존 고정 창 청킹(scripts/pdf_quality.py chunk_pages)과 같은 규칙.

    페이지마다 size 글자 창을 step 글자 간격으로 자른다(overlap = size - step). 문장·문단 경계를 보지 않는다.
    """
    if not 0 < step <= size:
        raise ValueError("require 0 < step <= size")
    sha = fixtures.document_sha256(doc)
    rows = []
    for page, content in sorted(doc["pages"].items()):
        for j in range(0, len(content), step):
            piece = content[j:j + size].strip()
            if piece:
                rows.append({"id": f"{sha}:{page}:{j}", "page": page, "content": piece})
    return rows


def ends_mid_sentence(text: str) -> bool:
    return not text.rstrip().endswith((".", "다", ")", "'", "\""))


def compare_splitters(config: SplitterConfig = DEFAULT_CONFIG) -> list[dict]:
    """문서별 고정 창 vs RCTS: 청크 수, 길이 범위, 문장 중간에서 끊긴 청크 수."""
    rows = []
    for doc in fixtures.DOCUMENTS:
        fixed = fixed_window(doc, config.chunk_size, config.chunk_size - config.chunk_overlap)
        rcts = split_documents(page_documents(doc), config)
        rows.append({
            "document_key": doc["document_key"], "pages": len(doc["pages"]),
            "page_chars": [len(t) for _, t in sorted(doc["pages"].items())],
            "fixed_window": {"chunks": len(fixed), "lengths": [len(r["content"]) for r in fixed],
                             "cut_mid_sentence": sum(ends_mid_sentence(r["content"]) for r in fixed)},
            "rcts": {"chunks": len(rcts), "lengths": [len(c.page_content) for c in rcts],
                     "cut_mid_sentence": sum(ends_mid_sentence(c.page_content) for c in rcts)},
        })
    return rows


def compare_configs(a: SplitterConfig = DEFAULT_CONFIG, b: SplitterConfig = SMALL_CONFIG) -> list[dict]:
    """같은 문서를 두 RCTS 설정으로 나눈 청크 수와 가장 짧은 청크(꼬리 조각) 길이."""
    rows = []
    for doc in fixtures.DOCUMENTS:
        pages = page_documents(doc)
        ca, cb = split_documents(pages, a), split_documents(pages, b)
        rows.append({"document_key": doc["document_key"],
                     a.config_id: {"chunks": len(ca), "shortest": min(len(c.page_content) for c in ca)},
                     b.config_id: {"chunks": len(cb), "shortest": min(len(c.page_content) for c in cb)}})
    return rows
