"""경로 B(제출용): LangChain PyPDFLoader + RecursiveCharacterTextSplitter로 PDF를 로딩·청킹한다.

경로 A(학습용, app/indexing/loader.py·chunker.py)와 **같은 정책**을 유지한다.
- 페이지 번호: PyPDFLoader의 metadata["page"]는 0부터 시작한다 → +1 해서 1부터로 바꾸고 순서를 검사한다.
- 정규화 → 개인정보 가림(normalize → redact) → MIN_PAGE_CHARS(30자) 미만 쪽은 empty_pages로 뺀다.
- 페이지를 넘는 청크를 만들지 않는다(인용 [[문서-p쪽-…]]이 정확한 쪽을 가리키게).
- chunk_id는 "<문서ID>-p<쪽 3자리>-l<순번 2자리>" (예: D05-p001-l00). 경로 A의 "-c"와 겹치지 않으므로
  경로 B로 색인해도 경로 A의 chunk_id를 덮어쓰지 않는다.

손상 페이지 처리(PyPDFLoader 동작)
- PyPDFLoader(정확히는 PyPDFParser.lazy_parse)는 페이지마다 pypdf `page.extract_text()`를 부르지만
  **페이지 단위 try/except가 없다.** 한 쪽에서 예외가 나면 load()는 문서 전체가 실패하고, lazy_load()는
  그 쪽까지 내보낸 Document만 남긴 채 멈춘다.
- 그래서 여기서는 lazy_load()로 한 쪽씩 받다가 예외가 나면 그 쪽을 error_pages에 기록하고,
  남은 쪽은 pypdf로 페이지마다 따로 추출해 이어 간다(경로 A와 같은 "손상 쪽만 건너뛰기" 결과).
  어떤 쪽이 대체 추출로 처리됐는지는 notes에 남긴다.

langchain-community·langchain-text-splitters는 기본 requirements.txt에 없다(심화 과정 전용).
없으면 AdvancedDepsMissing을 내고 설치 명령을 안내한다.
"""
from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from app.indexing.chunker import CHUNK_CHARS, OVERLAP_CHARS, Chunk, content_hash
from app.indexing.loader import MIN_PAGE_CHARS, LoadedDocument, PageRecord, normalize, redact

INSTALL_HINT = ("심화(해커톤) 경로 B에는 langchain-community·langchain-text-splitters가 필요합니다. "
                "starter-kit 폴더에서  .\\.venv\\Scripts\\python -m pip install -r backend\\requirements-advanced.txt  "
                "를 실행한 뒤 다시 시도하세요(기본 실습에는 필요 없습니다).")
# 한국어 문서용 구분자: 문단 → 줄 → 문장 끝(". ") → 한국어 종결("다. ") → 공백 → 글자.
# 참고: RecursiveCharacterTextSplitter는 목록에서 '본문에 들어 있는 첫 구분자'를 고른다. "다. "는 ". "를 포함하므로
# ". "가 있는 본문에서는 "다. "가 먼저 쓰일 일이 없다(순서를 바꾸면 "다. "가 우선한다). 실험해 볼 지점이다.
KOREAN_SEPARATORS = ["\n\n", "\n", ". ", "다. ", " ", ""]
PATH_B_MARKER = "l"                       # chunk_id 표식: 경로 A는 c, 경로 B는 l(LangChain)
SENTENCE_END = set(".!?。다요")            # 경로 A chunker의 문장 분리 규칙(_SENT)과 같은 문자


class AdvancedDepsMissing(RuntimeError):
    """심화 패키지(langchain-community / langchain-text-splitters)가 설치되지 않음."""


def require_advanced() -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import langchain_community  # noqa: F401
            import langchain_text_splitters  # noqa: F401
    except ImportError as exc:
        raise AdvancedDepsMissing(INSTALL_HINT) from exc


def _default_loader(path: Path):
    require_advanced()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")           # langchain-community 지원 종료 예고(DeprecationWarning)
        from langchain_community.document_loaders import PyPDFLoader
    return PyPDFLoader(str(path))


@dataclass
class LcLoadedDocument(LoadedDocument):
    """경로 A의 LoadedDocument와 같은 필드 + 어떤 로더를 썼는지와 처리 메모."""
    loader: str = "PyPDFLoader"
    notes: list[str] = field(default_factory=list)


def _accept(doc: LoadedDocument, page_no: int, raw: str) -> None:
    """경로 A load_pdf와 같은 정책: 정규화 → 개인정보 가림 → 짧은 쪽 제외."""
    text, hits = redact(normalize(raw or ""))
    for k, v in hits.items():
        doc.pii_hits[k] = doc.pii_hits.get(k, 0) + v
    if len(text) < MIN_PAGE_CHARS:
        doc.empty_pages.append(page_no)
        return
    doc.pages.append(PageRecord(doc.document_id, page_no, text))


def _continue_with_pypdf(doc: LcLoadedDocument, path: Path, after_page: int) -> None:
    """PyPDFLoader가 멈춘 뒤 남은 쪽(after_page+1 ~ 끝)을 pypdf로 한 쪽씩 추출한다."""
    from pypdf import PdfReader
    try:
        reader = PdfReader(str(path))
    except Exception as exc:  # noqa: BLE001 — 파일 자체를 열 수 없음
        doc.notes.append(f"대체 추출 불가({type(exc).__name__}): 파일을 열 수 없습니다.")
        return
    doc.pages_total = len(reader.pages)
    for i in range(after_page + 1, len(reader.pages) + 1):
        try:
            raw = reader.pages[i - 1].extract_text() or ""
        except Exception as exc:  # noqa: BLE001 — 손상 쪽은 기록만 하고 건너뛴다(경로 A와 같음)
            doc.error_pages.append({"page": i, "error": type(exc).__name__})
            continue
        _accept(doc, i, raw)
    if after_page + 1 <= len(reader.pages):
        doc.notes.append(f"{after_page + 1}~{len(reader.pages)}쪽은 pypdf 페이지 단위 추출로 처리")


def load_pdf_lc(document_id: str, path: Path, loader_factory: Callable[[Path], object] | None = None
                ) -> LcLoadedDocument:
    """PyPDFLoader로 페이지별 Document를 받아 경로 A와 같은 LoadedDocument 형태로 만든다."""
    path = Path(path)
    loader = (loader_factory or _default_loader)(path)
    doc = LcLoadedDocument(document_id=document_id, path=path, pages_total=0)
    seen = 0
    it = iter(loader.lazy_load())
    while True:
        try:
            d = next(it)
        except StopIteration:
            break
        except Exception as exc:  # noqa: BLE001 — PyPDFLoader는 페이지 단위로 예외를 삼키지 않는다
            broken = seen + 1
            doc.error_pages.append({"page": broken, "error": type(exc).__name__})
            doc.notes.append(f"PyPDFLoader가 {broken}쪽에서 {type(exc).__name__}로 중단")
            _continue_with_pypdf(doc, path, broken)
            break
        page0 = d.metadata.get("page")
        if not isinstance(page0, int) or page0 != seen:
            raise ValueError(f"PyPDFLoader 페이지 메타데이터가 예상과 다릅니다(page={page0!r}, 기대 {seen}, 0부터).")
        page_no = page0 + 1                                       # 0부터 → 1부터(경로 A·인용과 같은 기준)
        assert page_no >= 1
        doc.pages_total = max(doc.pages_total, int(d.metadata.get("total_pages") or 0), page_no)
        seen += 1
        _accept(doc, page_no, d.page_content)
    doc.pages_total = max(doc.pages_total, seen)
    return doc


def make_splitter():
    require_advanced()
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    # keep_separator="end": 문장 끝 마침표가 앞 청크에 남는다(다음 청크가 ". "로 시작하지 않게).
    return RecursiveCharacterTextSplitter(chunk_size=CHUNK_CHARS, chunk_overlap=OVERLAP_CHARS,
                                          separators=KOREAN_SEPARATORS, keep_separator="end",
                                          length_function=len, strip_whitespace=True)


def lc_chunk_id(document_id: str, page: int, ordinal: int) -> str:
    return f"{document_id}-p{page:03d}-{PATH_B_MARKER}{ordinal:02d}"


def split_page(page: PageRecord, splitter=None) -> list[Chunk]:
    """한 쪽 안에서만 나눈다(페이지 경계 유지). 결과는 경로 A의 Chunk와 같은 형태."""
    splitter = splitter or make_splitter()
    texts = [t for t in splitter.split_text(page.text) if t.strip()]
    return [Chunk(chunk_id=lc_chunk_id(page.document_id, page.page, i), document_id=page.document_id,
                  page=page.page, ordinal=i, text=t, content_hash=content_hash(t))
            for i, t in enumerate(texts)]


def split_document(loaded: LoadedDocument, splitter=None) -> list[Chunk]:
    splitter = splitter or make_splitter()
    return [c for p in loaded.pages for c in split_page(p, splitter)]


# ---------------------------------------------------------------- 경로 A·B 비교
_WS = re.compile(r"\s+")


def _squeeze(text: str) -> str:
    return _WS.sub("", text)


def _starts(page_text: str, chunks: list[Chunk]) -> list[int]:
    """각 청크가 페이지 본문(공백 제거 기준)의 몇 번째 글자에서 시작하는지. 못 찾으면 -1."""
    page_sq = _squeeze(page_text)
    out, cursor = [], 0
    for c in chunks:
        head = _squeeze(c.text)[:24]
        pos = page_sq.find(head, cursor) if head else -1
        if pos < 0 and head:
            pos = page_sq.find(head)
        out.append(pos)
        if pos >= 0:
            cursor = pos + 1
    return out


def _mid_sentence(page_text: str, starts: list[int]) -> int:
    """첫 청크를 뺀 나머지 중, 시작 직전 글자가 문장 끝(.!?。다요)이 아닌 청크 수(문장 중간에서 시작)."""
    sq = _squeeze(page_text)
    return sum(1 for pos in starts[1:] if pos > 0 and sq[pos - 1] not in SENTENCE_END)


def _overlap(prev: str, nxt: str) -> int:
    """prev의 끝과 nxt의 앞이 겹치는 글자 수(가장 긴 것)."""
    for k in range(min(len(prev), len(nxt), CHUNK_CHARS), 0, -1):
        if prev.endswith(nxt[:k]):
            return k
    return 0


def _side_stats(page_text: str, chunks: list[Chunk]) -> dict:
    lens = [len(c.text) for c in chunks]
    starts = _starts(page_text, chunks)
    overlaps = [_overlap(a.text, b.text) for a, b in zip(chunks, chunks[1:])]
    return {"chunks": len(chunks), "avg_len": round(sum(lens) / len(lens), 1) if lens else 0,
            "max_len": max(lens) if lens else 0, "mid_sentence_starts": _mid_sentence(page_text, starts),
            "overlap_chars": sum(overlaps), "starts": starts}


def compare_paths(document_id: str, path: Path, splitter=None, sample_limit: int = 3) -> dict:
    """같은 PDF를 경로 A(PdfReader + 직접 만든 chunker)와 경로 B(PyPDFLoader + RecursiveCharacterTextSplitter)로
    처리해 쪽별 차이를 숫자로 돌려준다. 어느 쪽이 '더 낫다'는 판정은 하지 않는다."""
    from app.indexing.chunker import chunk_page
    from app.indexing.loader import load_pdf
    path = Path(path)
    a_doc = load_pdf(document_id, path)                         # 경로 A (TODO 1-1)
    b_doc = load_pdf_lc(document_id, path)                      # 경로 B
    splitter = splitter or make_splitter()
    a_pages = {p.page: p for p in a_doc.pages}
    b_pages = {p.page: p for p in b_doc.pages}
    pages, samples = [], []
    tot = {"a_chunks": 0, "b_chunks": 0, "identical": 0, "a_mid": 0, "b_mid": 0, "a_overlap": 0, "b_overlap": 0,
           "boundary_only_a": 0, "boundary_only_b": 0, "page_text_identical": 0}
    a_lens, b_lens = [], []
    for no in sorted(set(a_pages) | set(b_pages)):
        pa, pb = a_pages.get(no), b_pages.get(no)
        ca = chunk_page(pa) if pa else []                       # 경로 A (TODO 1-2)
        cb = split_page(pb, splitter) if pb else []
        text = (pa or pb).text
        sa, sb = _side_stats(text, ca), _side_stats(text, cb)
        same_text = bool(pa and pb and pa.text == pb.text)
        ta, tb = {c.text for c in ca}, {c.text for c in cb}
        identical = len(ta & tb)
        starts_a, starts_b = set(sa.pop("starts")), set(sb.pop("starts"))
        only_b, only_a = sorted(starts_b - starts_a), sorted(starts_a - starts_b)
        pages.append({"page": no, "page_text_identical": same_text, "a": sa, "b": sb, "identical_chunks": identical,
                      "boundary_only_a": len(only_a), "boundary_only_b": len(only_b)})
        sq = _squeeze(text)
        for pos in only_b:
            if len(samples) >= sample_limit or pos < 0:
                break
            samples.append({"page": no, "before": sq[max(0, pos - 18):pos], "path_b_starts": sq[pos:pos + 24],
                            "mid_sentence": pos > 0 and sq[pos - 1] not in SENTENCE_END})
        tot["a_chunks"] += len(ca)
        tot["b_chunks"] += len(cb)
        tot["identical"] += identical
        tot["a_mid"] += sa["mid_sentence_starts"]
        tot["b_mid"] += sb["mid_sentence_starts"]
        tot["a_overlap"] += sa["overlap_chars"]
        tot["b_overlap"] += sb["overlap_chars"]
        tot["boundary_only_a"] += len(only_a)
        tot["boundary_only_b"] += len(only_b)
        tot["page_text_identical"] += same_text
        a_lens += [len(c.text) for c in ca]
        b_lens += [len(c.text) for c in cb]

    def side(doc: LoadedDocument, lens: list[int], mid: int, overlap: int) -> dict:
        return {"pages_total": doc.pages_total, "pages_ok": len(doc.pages), "empty_pages": doc.empty_pages,
                "error_pages": doc.error_pages, "pii_hits": dict(doc.pii_hits), "chunks": len(lens),
                "avg_len": round(sum(lens) / len(lens), 1) if lens else 0, "max_len": max(lens) if lens else 0,
                "mid_sentence_starts": mid, "overlap_chars": overlap}

    union = tot["a_chunks"] + tot["b_chunks"] - tot["identical"]
    return {
        "document_id": document_id,
        "a": side(a_doc, a_lens, tot["a_mid"], tot["a_overlap"]),
        "b": {**side(b_doc, b_lens, tot["b_mid"], tot["b_overlap"]), "notes": b_doc.notes},
        "identical_chunks": tot["identical"],
        "identical_ratio": round(tot["identical"] / union, 3) if union else 1.0,     # 같은 텍스트 청크 / 합집합
        "boundary_only_a": tot["boundary_only_a"], "boundary_only_b": tot["boundary_only_b"],
        "page_text_identical": tot["page_text_identical"],
        "pages": pages, "samples": samples,
    }
