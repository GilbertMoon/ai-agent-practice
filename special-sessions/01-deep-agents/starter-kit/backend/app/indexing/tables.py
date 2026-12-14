"""(심화·선택) PDF 표 추출 → 구조 검증 → 행 단위 청크.

기본 실습 경로(loader.py → chunker.py → indexer.py)는 이 모듈을 import하지 않는다. pdfplumber가 없어도
기본 실습은 그대로 돈다. 이 모듈은 pdfplumber를 함수 안에서만(지연) import한다.

흐름
1. 쪽마다 pdfplumber로 표 영역을 찾는다(공백 정규화 전에: 정규화는 열 배치를 지워 버린다).
2. 칸 격자(grid)와 병합 정보(span)를 TableRecord로 만들고, 칸마다 개인정보 가림(redact)을 적용한다.
3. 검증기(validate)가 표마다 PASS / REVIEW_PENDING / FAIL과 이유 목록을 낸다.
   - 검증은 '구조' 검사다(열 수, 머리글↔값 대응, 단위 누락, 행 밀림, 빈 표, 쪽 넘김 이어짐).
     PASS라고 해서 숫자 값이 원문과 같다고 보증하지 않는다. 값의 정확성은 원문 대조(사람)가 필요하다.
4. 1차(선 기준) 결과가 REVIEW_PENDING이면 2차(글자 배치 기준)로 한 번만 다시 뽑아 재검증한다.
   그래도 해결되지 않으면 REVIEW_PENDING으로 둔다. 모델로 승인하지 않는다.
5. PASS 표만 행 단위 청크로 만든다. REVIEW_PENDING/FAIL 표는 검토 대기 파일(JSON)로 보내고 색인에서 뺀다.
   그 표의 글자는 본문 텍스트에 그대로 남는다(정보가 사라지지 않게). PASS 표 영역은 본문에서 잘라 내
   같은 내용이 두 번 색인되지 않게 한다(split_page의 body_text).

청크 형식(chunker.Chunk와 같은 필드 → 기존 UPSERT SQL로 저장 가능)
- chunk_id: <표 ID>r<행 2자리>  예) D08-p001-t01r02   (긴 행을 나누면 뒤에 s1, s2 …)
- ordinal: 1000 + 표번호*100 + 행번호 (본문 청크 순번 0, 1, 2 …와 겹치지 않게)
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.indexing.chunker import Chunk, content_hash
from app.indexing.loader import normalize, redact

PASS, REVIEW, FAIL = "PASS", "REVIEW_PENDING", "FAIL"
TABLE_ORDINAL_BASE = 1000
ROW_CHAR_BUDGET = 800
EMPTY_MARK = "(빈칸)"            # 빈칸("")은 0과 다르다. 값을 지어내지 않고 빈칸이라고 쓴다.

LINES_SETTINGS = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
TEXT_SETTINGS = {"vertical_strategy": "text", "horizontal_strategy": "text"}

PIP_HINT = ("pdfplumber가 설치되어 있지 않습니다. 표·그림 심화 실습은 선택 패키지가 필요합니다. "
            "starter-kit 폴더에서: .\\.venv\\Scripts\\python -m pip install -r backend\\requirements-advanced.txt")


class AdvancedDependencyError(RuntimeError):
    """선택 패키지(pdfplumber)가 없을 때."""


def require_pdfplumber():
    try:
        import pdfplumber  # noqa: PLC0415 — 지연 import(기본 실습 경로에서 불필요)
    except ImportError as exc:
        raise AdvancedDependencyError(PIP_HINT) from exc
    return pdfplumber


# ---------------------------------------------------------------- 자료 구조
@dataclass
class Span:
    row: int
    col: int
    rowspan: int = 1
    colspan: int = 1


@dataclass
class TableRow:
    row_no: int                      # 데이터 행 번호(1부터, 머리글·제목·구분 행 제외)
    label: str                       # 행 이름(첫 열 값, 연번 열이 있으면 '연번 + 다음 열')
    cells: list[str | None]          # 열마다 값. "" = 빈칸, None = 왼쪽 칸과 가로 병합
    carried: list[bool]              # 위 칸과 세로 병합되어 이어받은 값인지
    section: str | None = None       # 표 안 구분 행(예: '1. 공통')


@dataclass
class ValidationConfig:
    """검증 기준. 표 종류마다 바꿔 쓸 수 있다."""
    require_unit_for_numeric: bool = True                  # 숫자만 있는 열은 단위가 어딘가에 있어야 한다
    unit_required_keywords: tuple[str, ...] = ("높이", "폭", "길이", "간격", "하중", "두께", "거리", "금액", "면적", "무게")
    index_column_pattern: str = r"^(연번|번호|순번|No\.?|NO\.?)$"
    max_header_chars: int = 40
    min_area: float = 4000.0                               # pt² — 이보다 작으면 그림 속 라벨·장식 상자로 본다
    shift_majority: float = 0.75                           # 열 형식(숫자/문자) 다수결 기준


@dataclass
class TableRecord:
    document_id: str
    page: int
    table_no: int
    grid: list[list[str | None]]                 # 개인정보 가림 후 칸 격자(None = 병합으로 덮인 칸)
    spans: list[Span] = field(default_factory=list)
    bbox: tuple[float, float, float, float] | None = None
    page_height: float | None = None
    caption_above: str | None = None
    source_url: str = ""
    strategy: str = "lines"
    # structure()가 채운다
    title: str | None = None
    title_source: str | None = None              # caption_above | title_row | continued
    header_rows: list[list[str]] = field(default_factory=list)
    header_raw: list[str] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    rows: list[TableRow] = field(default_factory=list)
    units: dict[str, str] = field(default_factory=dict)
    table_unit: str | None = None
    notes: list[str] = field(default_factory=list)
    title_rows: list[str] = field(default_factory=list)
    continuation_of: str | None = None
    header_repeated: bool = False
    page_text: str | None = None                 # 머리글 잘림 검사용(쪽 전체 원문 텍스트, 저장하지 않음)
    # validate()가 채운다
    verdict: str = ""
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pii_hits: dict[str, int] = field(default_factory=dict)

    @property
    def table_id(self) -> str:
        return f"{self.document_id}-p{self.page:03d}-t{self.table_no:02d}"

    @property
    def ncols(self) -> int:
        return max((len(r) for r in self.grid), default=0)

    def summary(self) -> dict:
        return {"table_id": self.table_id, "document_id": self.document_id, "page": self.page,
                "verdict": self.verdict, "reasons": self.reasons, "warnings": self.warnings,
                "strategy": self.strategy, "title": self.title, "title_source": self.title_source,
                "columns": self.columns, "units": self.units, "table_unit": self.table_unit,
                "data_rows": len(self.rows), "continuation_of": self.continuation_of,
                "bbox": [round(x, 1) for x in self.bbox] if self.bbox else None,
                "notes": self.notes, "source_url": self.source_url,
                "spans": [asdict(s) for s in self.spans if s.rowspan > 1 or s.colspan > 1],
                "grid_preview": self.grid[:4]}


# ---------------------------------------------------------------- 칸 정리
_UNIT_WORDS = (r"mm|cm|km|m|kgf|kg|t|톤|%|원|천원|만원|백만원|억원|억|명|개|회|일|시간|분|초|㎜|㎝|㎞|㎡|㎥|㎏|m2|m3|°|"
               r"미터|센티미터|밀리미터|킬로그램")
_HEADER_UNIT = re.compile(rf"[(\[]\s*(?:단위\s*[:：]?\s*)?({_UNIT_WORDS})\s*[)\]]", re.I)
_TABLE_UNIT = re.compile(rf"단위\s*[:：]\s*({_UNIT_WORDS})", re.I)
_NUM = re.compile(r"^[<>≤≥약]?\s*\d[\d,]*(\.\d+)?(\s*[~∼\-]\s*\d[\d,]*(\.\d+)?)?$")
_NUM_UNIT = re.compile(rf"^[<>≤≥약]?\s*\d[\d,]*(\.\d+)?(\s*[~∼\-]\s*\d[\d,]*(\.\d+)?)?\s*({_UNIT_WORDS})"
                       r"(\s*(이상|이하|미만|초과))?$", re.I)
_SPACED = re.compile(r"^(\S )+\S$")             # '재 해 개 요'처럼 글자마다 띄운 머리글


def clean_cell(value: str | None, hits: dict[str, int] | None = None) -> str | None:
    """칸 값 정리: None(병합으로 덮인 칸)은 그대로, 나머지는 정규화 + 개인정보 가림. 줄바꿈은 유지한다."""
    if value is None:
        return None
    text, h = redact(normalize(value))
    if hits is not None:
        for k, v in h.items():
            hits[k] = hits.get(k, 0) + v
    return text


def flat(value: str | None) -> str:
    """줄바꿈·연속 공백을 한 칸 공백으로(행 텍스트용)."""
    return " ".join((value or "").split())


def header_name(value: str | None) -> str:
    v = flat(value)
    return v.replace(" ", "") if _SPACED.match(v) else v


def cell_kind(value: str | None) -> str:
    """'' → empty, 숫자(단위 포함 가능) → num, 그 밖 → text."""
    v = flat(value)
    if not v:
        return "empty"
    if _NUM.match(v) or _NUM_UNIT.match(v):
        return "num"
    return "text"


def _bounded_in(piece: str, text: str) -> bool:
    """piece가 text 안에서 단어 경계(앞뒤가 글자·숫자가 아님)로 나타나는지. 공백 차이는 무시한다."""
    tokens = piece.split()
    if not tokens:
        return True
    pat = r"\s*".join(re.escape(t) for t in tokens)
    return re.search(rf"(?<![가-힣A-Za-z0-9]){pat}(?![가-힣A-Za-z0-9])", text) is not None


def has_unit_suffix(value: str | None) -> bool:
    v = flat(value)
    return bool(v) and bool(_NUM_UNIT.match(v)) and not _NUM.match(v)


# ---------------------------------------------------------------- 병합 정보
def infer_spans(grid: list[list[str | None]]) -> list[Span]:
    """병합 정보가 없을 때(합성 격자 등) None 배치로 추정한다.
    첫 열의 None, 또는 왼쪽 칸도 세로 병합인 None → 세로 병합. 왼쪽에 값/가로 병합이 있는 None → 가로 병합."""
    n = max((len(r) for r in grid), default=0)
    kind: list[list[str]] = []                  # origin | h | v
    origin_of: dict[tuple[int, int], tuple[int, int]] = {}
    for r, row in enumerate(grid):
        kr = []
        for c in range(n):
            val = row[c] if c < len(row) else None
            if val is not None:
                kr.append("origin")
                origin_of[(r, c)] = (r, c)
            elif c > 0 and kr[c - 1] in ("origin", "h"):
                kr.append("h")
                origin_of[(r, c)] = origin_of[(r, c - 1)]
            elif r > 0 and (r - 1, c) in origin_of:
                kr.append("v")
                origin_of[(r, c)] = origin_of[(r - 1, c)]
            else:
                kr.append("orphan")
        kind.append(kr)
    spans: dict[tuple[int, int], Span] = {}
    for (r, c), (orr, oc) in origin_of.items():
        s = spans.setdefault((orr, oc), Span(orr, oc))
        s.rowspan = max(s.rowspan, r - orr + 1)
        s.colspan = max(s.colspan, c - oc + 1)
    return sorted(spans.values(), key=lambda s: (s.row, s.col))


def _origin_map(rec: TableRecord) -> dict[tuple[int, int], tuple[int, int]]:
    out: dict[tuple[int, int], tuple[int, int]] = {}
    for s in rec.spans:
        for r in range(s.row, s.row + s.rowspan):
            for c in range(s.col, s.col + s.colspan):
                out.setdefault((r, c), (s.row, s.col))
    return out


# ---------------------------------------------------------------- 구조화
def structure(rec: TableRecord) -> TableRecord:
    """격자 → 제목 행, 머리글(여러 단 가능), 열 이름, 데이터 행, 단위, 각주."""
    if not rec.spans:
        rec.spans = infer_spans(rec.grid)
    n = rec.ncols
    omap = _origin_map(rec)
    span_at = {(s.row, s.col): s for s in rec.spans}

    def val(r: int, c: int) -> str | None:
        o = omap.get((r, c))
        if o is None:
            return None
        row = rec.grid[o[0]]
        return row[o[1]] if o[1] < len(row) else None

    def full_span(r: int) -> str | None:
        """한 칸이 행 전체를 덮는 행(제목·구분 행)이면 그 값."""
        s = span_at.get((r, 0))
        if s and s.colspan >= n and n > 1:
            return flat(val(r, 0))
        return None

    r = 0
    title_rows: list[str] = []
    while r < len(rec.grid) and full_span(r) is not None:
        t = full_span(r)
        if t:
            title_rows.append(t)
        r += 1
    rec.title_rows = title_rows
    header_rows_idx = []
    if r < len(rec.grid):
        header_rows_idx.append(r)
        # 다음 행이 머리글 2단인지: 값이 있는 칸이 모두 위 머리글의 가로 병합 아래에 있고, 나머지는 머리글에서 세로 병합
        while r + 1 < len(rec.grid) and len(header_rows_idx) < 3:
            prev, nxt = header_rows_idx[-1], r + 1
            under_merge = {c for c in range(n) if (s := span_at.get(omap.get((prev, c), (-1, -1))))
                           and s.colspan > 1 and s.row <= prev < s.row + s.rowspan}
            own = [c for c in range(n) if omap.get((nxt, c)) == (nxt, c)]
            vert = [c for c in range(n) if c not in own and omap.get((nxt, c), (nxt, c))[0] < nxt]
            if own and set(own) <= under_merge and len(own) + len(vert) == n \
                    and all(cell_kind(val(nxt, c)) == "text" for c in own):
                header_rows_idx.append(nxt)
                r = nxt
            else:
                break
        r += 1
    rec.header_rows = [[flat(val(h, c)) for c in range(n)] for h in header_rows_idx]
    rec.header_raw = [val(header_rows_idx[0], c) or "" for c in range(n)] if header_rows_idx else []
    cols = []
    for c in range(n):
        parts: list[str] = []
        for h in header_rows_idx:
            p = header_name(val(h, c))
            if p and (not parts or parts[-1] != p):
                parts.append(p)
        cols.append(" / ".join(parts))
    rec.columns = cols

    # 제목: 표 위 캡션 줄 → 표 안 제목 행 순서. 둘 다 있으면 이어 붙인다.
    title_parts = [t for t in [rec.caption_above] + title_rows if t]
    if title_parts and not rec.title:
        rec.title = " · ".join(title_parts)
        rec.title_source = "caption_above" if rec.caption_above else "title_row"

    # 단위: 머리글 괄호 → 열 단위, 제목·각주의 '단위: …' → 표 단위
    rec.units = {}
    for c, name in enumerate(cols):
        m = _HEADER_UNIT.search(name)
        if m:
            rec.units[name] = m.group(1)
    for text in [rec.title or ""] + title_rows:
        m = _TABLE_UNIT.search(text)
        if m:
            rec.table_unit = m.group(1)

    idx_col = next((c for c, name in enumerate(cols) if re.match(ValidationConfig.index_column_pattern, name)), None)
    rec.rows, rec.notes = [], []
    section = None
    row_no = 0
    for rr in range(r, len(rec.grid)):
        fs = full_span(rr)
        if fs is not None:
            section = fs or section
            m = _TABLE_UNIT.search(fs or "")
            if m:
                rec.table_unit = m.group(1)
            continue
        cells: list[str | None] = []
        carried: list[bool] = []
        for c in range(n):
            o = omap.get((rr, c))
            if o is None:                      # 덮는 칸을 찾지 못함 → 빈 칸으로 두고 검증기가 열 수를 본다
                cells.append("")
                carried.append(False)
            elif o[0] == rr and o[1] != c:     # 가로 병합
                cells.append(None)
                carried.append(False)
            else:
                cells.append(val(rr, c) or "")
                carried.append(o[0] != rr)
        if all(not flat(v) for v, k in zip(cells, carried) if not k):
            # 새 값이 하나도 없는 행(이어받은 값만 있음) — 빈 데이터 행도 행으로 남긴다(점검표의 빈 칸 등)
            pass
        row_no += 1
        first = next((c for c in range(n) if c != idx_col and flat(cells[c])), None)
        label = flat(cells[first]) if first is not None else ""
        if idx_col is not None and flat(cells[idx_col]):
            label = f"{flat(cells[idx_col])} {label}".strip()
        rec.rows.append(TableRow(row_no, label, cells, carried, section))
        for c, v in enumerate(cells):
            if v and not carried[c]:
                for line in v.split("\n"):
                    s = line.strip()
                    if s.startswith(("*", "※", "주)")):
                        rec.notes.append(f"행 {row_no}: {s}")
    return rec


# ---------------------------------------------------------------- 검증
def validate(rec: TableRecord, cfg: ValidationConfig | None = None) -> tuple[str, list[str]]:
    """구조 검증. 결과를 rec.verdict / rec.reasons에도 기록한다.

    PASS는 '구조가 일관되다'는 뜻일 뿐이다. 숫자 값이 원문과 같은지(OCR·추출 오류)는 보증하지 않는다.
    """
    cfg = cfg or ValidationConfig()
    fail: list[str] = []
    review: list[str] = []
    n = rec.ncols
    if rec.bbox:
        x0, top, x1, bottom = rec.bbox
        if top < 0 or (rec.page_height and bottom > rec.page_height + 1):
            fail.append("표 영역이 쪽 밖에 걸침 — 머리 장식 상자 등 데이터 표가 아님")
        elif (x1 - x0) * (bottom - top) < cfg.min_area:
            fail.append(f"표 영역이 너무 작음({(x1 - x0) * (bottom - top):.0f}pt²) — 그림 속 라벨 의심")
    if n < 2:
        fail.append("열이 1개 — 데이터 표가 아니라 레이아웃 상자(사진 틀 등)로 보임")
    if not rec.rows:
        fail.append("빈 표 — 데이터 행 없음")
    elif all(not flat(v) for row in rec.rows for v in row.cells if v is not None):
        fail.append("빈 표 — 모든 데이터 칸이 비어 있음")
    if fail:
        rec.verdict, rec.reasons = FAIL, fail
        return rec.verdict, rec.reasons

    # 열 수 일관성(병합 고려): 행마다 덮인 칸 수가 열 수와 같아야 한다
    omap = _origin_map(rec)
    for r, row in enumerate(rec.grid):
        covered = sum(1 for c in range(n) if (r, c) in omap)
        if len(row) != n or covered != n:
            review.append(f"열 수 불일치: 격자 {r + 1}행은 {len(row)}칸(병합 반영 {covered}칸), 표는 {n}열")
            break
    # 머리글 ↔ 값 대응
    hdr = rec.header_rows[0] if rec.header_rows else []
    if not hdr:
        review.append("머리글 행 없음")
    else:
        if any(cell_kind(h) == "num" for h in hdr if h):
            review.append("머리글에 숫자 값 — 머리글 없는 표(쪽 넘김 이어짐 등) 의심")
        if any(len(h) > cfg.max_header_chars for h in rec.columns):
            review.append(f"머리글 판별 불가 — 머리글 후보가 {cfg.max_header_chars}자를 넘는 문장")
        empty_named = [c for c, name in enumerate(rec.columns) if not name]
        for c in empty_named:
            if any(flat(row.cells[c]) for row in rec.rows if row.cells[c] is not None and not row.carried[c]):
                review.append(f"머리글 없는 열({c + 1}열)에 값이 있음")
                break
        if len(empty_named) * 2 >= n:
            review.append("머리글 행 판별 불가 — 열 이름 절반 이상이 비어 있음")
        distinct = {name for name in rec.columns if name}
        if n >= 3 and len(distinct) * 2 < n:
            review.append(f"열 구분 불가 — 머리글 {len(distinct)}종이 {n}열을 덮음(입력 양식형 표 의심)")
        if any(name and not re.search(r"[가-힣A-Za-z0-9]", name) for name in rec.columns):
            review.append("머리글이 기호뿐인 열이 있음")
        if rec.page_text:
            for h in rec.header_raw:
                for piece in (p.strip() for p in (h or "").split("\n")):
                    if piece and not _bounded_in(piece, rec.page_text):
                        review.append(f"머리글 '{piece[:15]}'이(가) 원문에서 단어 중간에 걸침 — 열 경계 오류 의심")
                        break
                else:
                    continue
                break
    # 행 밀림(열 형식 다수결과 다른 값) + 단위 누락
    for c, name in enumerate(rec.columns):
        vals = [(row.row_no, flat(row.cells[c])) for row in rec.rows
                if row.cells[c] is not None and not row.carried[c] and flat(row.cells[c])]
        if not vals:
            continue
        kinds = [cell_kind(v) for _, v in vals]
        is_index = bool(re.match(cfg.index_column_pattern, name or "")) or (
            all(k == "num" for k in kinds) and [v for _, v in vals] == [str(i) for i in range(1, len(vals) + 1)])
        if len(vals) >= 3:
            for major in ("num", "text"):
                share = kinds.count(major) / len(kinds)
                if share >= cfg.shift_majority and share < 1.0:
                    odd = [(rn, v) for (rn, v), k in zip(vals, kinds) if k != major]
                    rn, v = odd[0]
                    review.append(f"행 밀림 의심: {rn}행 '{name or c + 1}' 값 '{v[:20]}'의 형식이 다른 행과 다름"
                                  f"({'숫자' if major == 'num' else '문자'} 열에 {'문자' if major == 'num' else '숫자'})")
        if is_index:
            continue
        numeric_share = kinds.count("num") / len(kinds)
        needs = any(k in (name or "") for k in cfg.unit_required_keywords) and numeric_share > 0
        needs = needs or (cfg.require_unit_for_numeric and numeric_share > 0.5     # 숫자가 과반이고 2개 이상인 열
                          and kinds.count("num") >= 2)
        if needs:
            unit_known = bool(rec.units.get(name) or rec.table_unit or _HEADER_UNIT.search(rec.title or ""))
            with_suffix = sum(1 for _, v in vals if has_unit_suffix(v))
            if not unit_known and with_suffix * 2 < len(vals):
                review.append(f"단위 누락: '{name or c + 1}' 열(머리글·제목·값 어디에도 단위 없음)")
    if rec.continuation_of and not rec.header_repeated:
        review.append(f"쪽 넘김 이어짐 의심: 앞 쪽 표 {rec.continuation_of}와 열 수가 같고 머리글이 반복되지 않음 — 사람 확인 필요")
    rec.verdict, rec.reasons = (REVIEW, review) if review else (PASS, [])
    return rec.verdict, rec.reasons


# ---------------------------------------------------------------- 쪽 넘김 이어짐
def link_continuations(records: list[TableRecord]) -> None:
    """앞 쪽 마지막 표가 쪽 아래까지 오고, 다음 쪽 첫 표가 쪽 위에서 시작하며 열 수가 같으면 이어진 표로 본다.
    머리글이 반복되면(header_repeated) 제목을 이어받는다. 머리글이 없으면 validate가 REVIEW_PENDING으로 낸다."""
    by_page: dict[int, list[TableRecord]] = {}
    for t in records:
        by_page.setdefault(t.page, []).append(t)
    for t in records:
        prevs = by_page.get(t.page - 1)
        if not prevs or by_page[t.page][0] is not t or t.ncols < 2:
            continue
        p = max(prevs, key=lambda x: x.bbox[3] if x.bbox else 0)
        if p.ncols != t.ncols or not p.bbox or not t.bbox:
            continue
        ph, th = p.page_height or 842, t.page_height or 842
        if p.bbox[3] < ph * 0.8 or t.bbox[1] > th * 0.2:
            continue
        repeated = bool(p.header_rows and t.header_rows and p.header_rows[0] == t.header_rows[0])
        if repeated:
            t.continuation_of, t.header_repeated = p.table_id, True
            if not t.title and p.title:
                t.title, t.title_source = p.title, "continued"
            t.warnings.append(f"앞 쪽 표 {p.table_id}의 이어짐(머리글 반복) — 제목 이어받음")
        elif not t.title_rows and not t.caption_above and not _header_plausible(t):
            # 제목도 그럴듯한 머리글도 없이 쪽 맨 위에서 시작 → 머리글 없이 이어진 표일 수 있다(validate가 REVIEW)
            t.continuation_of, t.header_repeated = p.table_id, False


def _header_plausible(t: TableRecord, max_chars: int = 40) -> bool:
    h = t.header_rows[0] if t.header_rows else []
    named = [x for x in h if x]
    return bool(named) and len(named) * 2 > len(h) and all(len(x) <= max_chars and cell_kind(x) != "num" for x in named)


# ---------------------------------------------------------------- 행 → 청크
def _col_label(rec: TableRecord, c: int) -> str:
    name = rec.columns[c] or f"{c + 1}열"
    unit = rec.units.get(rec.columns[c])
    return name if not unit or unit in name else f"{name}({unit})"


def row_text_parts(rec: TableRecord, row: TableRow, budget: int = ROW_CHAR_BUDGET) -> list[str]:
    """행 하나를 검색용 텍스트로. 길면 나누되 조각마다 제목·열 이름·행 이름을 반복한다."""
    cols = ", ".join(dict.fromkeys(_col_label(rec, c) for c in range(rec.ncols)))
    head = f"[표] {rec.title or '(제목 없음)'} | 열: {cols}"
    if rec.table_unit:
        head += f" | 단위: {rec.table_unit}"
    if row.section:
        head += f" | 구분: {row.section}"
    label = row.label if len(row.label) <= 60 else row.label[:59] + "…"
    head += f" | 행: {label or row.row_no}"
    pairs: list[str] = []
    for c in range(rec.ncols):
        v = row.cells[c]
        if v is None:                                   # 가로 병합: 왼쪽 열 값에 이미 포함
            continue
        name = _col_label(rec, c)
        text = flat(v) or EMPTY_MARK
        if pairs and pairs[-1].startswith(f"{name}="):  # 같은 머리글 아래 하위 칸 → '>'로 잇는다
            pairs[-1] += f" > {text}"
        else:
            pairs.append(f"{name}={text}")
    body = "; ".join(pairs)
    if len(head) + 3 + len(body) <= budget:
        return [f"{head} | {body}"]
    room = max(200, budget - len(head) - 12)
    parts, buf = [], ""
    for p in pairs:
        while len(p) > room:
            if buf:
                parts.append(buf)
                buf = ""
            parts.append(p[:room])
            p = p[room:]
        cand = f"{buf}; {p}" if buf else p
        if len(cand) > room and buf:
            parts.append(buf)
            buf = p
        else:
            buf = cand
    if buf:
        parts.append(buf)
    return [f"{head} ({i}/{len(parts)}) | {p}" for i, p in enumerate(parts, 1)]


def table_chunks(rec: TableRecord) -> list[Chunk]:
    """PASS 표만 청크로 만든다(그 밖은 빈 목록)."""
    if rec.verdict != PASS:
        return []
    out: list[Chunk] = []
    for row in rec.rows:
        texts = row_text_parts(rec, row)
        for k, t in enumerate(texts, 1):
            cid = f"{rec.table_id}r{row.row_no:02d}" + (f"s{k}" if len(texts) > 1 else "")
            out.append(Chunk(chunk_id=cid, document_id=rec.document_id, page=rec.page,
                             ordinal=TABLE_ORDINAL_BASE + rec.table_no * 100 + row.row_no,
                             text=t, content_hash=content_hash(t)))
    return out


# ---------------------------------------------------------------- PDF에서 뽑기
def _spans_from_bbox(t) -> list[Span] | None:
    """pdfplumber Table의 칸 좌표로 실제 병합 범위를 계산한다. 실패하면 None(→ 추정)."""
    try:
        tops = sorted({round(r.bbox[1], 1) for r in t.rows})
        lefts = sorted({round(c.bbox[0], 1) for c in t.columns})
    except Exception:  # noqa: BLE001
        return None
    spans = []
    for x0, top, x1, bottom in t.cells:
        r0 = min(range(len(tops)), key=lambda i: abs(tops[i] - top))
        c0 = min(range(len(lefts)), key=lambda i: abs(lefts[i] - x0))
        r1 = max([i for i, y in enumerate(tops) if y < bottom - 1] or [r0])
        c1 = max([i for i, x in enumerate(lefts) if x < x1 - 1] or [c0])
        spans.append(Span(r0, c0, r1 - r0 + 1, c1 - c0 + 1))
    return sorted(spans, key=lambda s: (s.row, s.col))


def _caption_above(page, bbox) -> str | None:
    top = bbox[1]
    if top <= 2:
        return None
    region = page.crop((0, max(0, top - 30), page.width, top - 0.5))
    lines = [ln.strip() for ln in (region.extract_text() or "").split("\n") if ln.strip()]
    if not lines:
        return None
    cap = clean_cell(lines[-1])
    return cap if cap and len(cap) <= 120 else None


def _record_from_table(t, page, document_id: str, page_no: int, table_no: int, source_url: str,
                       strategy: str, page_text: str | None = None) -> TableRecord:
    hits: dict[str, int] = {}
    grid = [[clean_cell(v, hits) for v in row] for row in t.extract()]
    spans = _spans_from_bbox(t) or []
    rec = TableRecord(document_id, page_no, table_no, grid, bbox=tuple(t.bbox), page_height=float(page.height),
                      source_url=source_url, strategy=strategy, pii_hits=hits, page_text=page_text)
    if spans:
        # 좌표로 얻은 병합이 격자의 None 배치와 맞지 않으면 추정으로 대체한다
        origins = {(s.row, s.col) for s in spans}
        expected = {(r, c) for r, row in enumerate(grid) for c, v in enumerate(row) if v is not None}
        if origins != expected:
            rec.warnings.append("칸 좌표와 격자 병합이 다름 → 병합 추정 사용")
            spans = []
    rec.spans = spans
    if rec.bbox[1] >= 0:
        rec.caption_above = _caption_above(page, rec.bbox)
    return structure(rec)


@dataclass
class PageResult:
    document_id: str
    page: int
    tables: list[TableRecord] = field(default_factory=list)
    body_text: str = ""
    error: str | None = None


def _retry_text_strategy(page, rec: TableRecord, cfg: ValidationConfig) -> TableRecord | None:
    """2차 시도: 같은 영역을 글자 배치 기준으로 다시 뽑는다(1회)."""
    x0, top, x1, bottom = rec.bbox
    box = (max(0, x0), max(0, top), min(page.width, x1), min(page.height, bottom))
    if box[2] - box[0] < 5 or box[3] - box[1] < 5:
        return None
    try:
        found = page.crop(box).find_tables(TEXT_SETTINGS)
    except Exception:  # noqa: BLE001
        return None
    if not found:
        return None
    t = max(found, key=lambda x: (x.bbox[2] - x.bbox[0]) * (x.bbox[3] - x.bbox[1]))
    alt = _record_from_table(t, page, rec.document_id, rec.page, rec.table_no, rec.source_url, "text", rec.page_text)
    alt.caption_above = rec.caption_above
    alt.title = None
    structure(alt)
    alt.continuation_of, alt.header_repeated = rec.continuation_of, rec.header_repeated
    if rec.title_source == "continued":
        alt.title, alt.title_source = rec.title, rec.title_source
    validate(alt, cfg)
    return alt


def extract_document(pdf_path: Path, document_id: str, source_url: str = "",
                     cfg: ValidationConfig | None = None, pages: list[int] | None = None) -> list[PageResult]:
    """PDF 한 개: 쪽마다 표 찾기 → 구조화 → 이어짐 연결 → 검증(+1회 재시도) → 본문 텍스트(PASS 표 영역 제외)."""
    pdfplumber = require_pdfplumber()
    cfg = cfg or ValidationConfig()
    results: list[PageResult] = []
    try:
        pdf = pdfplumber.open(str(pdf_path))
    except Exception as exc:  # noqa: BLE001 — 손상 파일: 오류로 기록하고 끝낸다
        return [PageResult(document_id, 0, error=f"PDF 열기 실패: {type(exc).__name__}")]
    with pdf:
        all_tables: list[TableRecord] = []
        page_objs = {}
        for i, page in enumerate(pdf.pages, 1):
            if pages and i not in pages:
                continue
            pr = PageResult(document_id, i)
            page_objs[i] = page
            try:
                found = page.find_tables(LINES_SETTINGS)
                ptext = normalize(page.extract_text() or "") if found else None
                for k, t in enumerate(sorted(found, key=lambda x: (round(x.bbox[1]), x.bbox[0])), 1):
                    pr.tables.append(_record_from_table(t, page, document_id, i, k, source_url, "lines", ptext))
            except Exception as exc:  # noqa: BLE001
                pr.error = f"표 추출 오류: {type(exc).__name__}"
            all_tables.extend(pr.tables)
            results.append(pr)
        link_continuations(all_tables)
        for pr in results:
            page = page_objs[pr.page]
            for j, rec in enumerate(pr.tables):
                validate(rec, cfg)
                if rec.verdict == REVIEW:
                    alt = _retry_text_strategy(page, rec, cfg)
                    if alt and alt.verdict == PASS:
                        alt.warnings.append("1차(선 기준) 검토 필요 → 2차(글자 배치 기준) 재추출 통과: "
                                            + "; ".join(rec.reasons))
                        pr.tables[j] = alt
                    else:
                        rec.warnings.append("2차(글자 배치 기준) 재추출도 해결 안 됨" if alt else
                                            "2차(글자 배치 기준) 재추출 결과 없음")
            pass_boxes = [t.bbox for t in pr.tables if t.verdict == PASS and t.bbox]
            pr.body_text = body_text(page, pass_boxes)
    return results


def body_text(page, boxes: list[tuple]) -> str:
    """표 영역(boxes) 안의 글자를 뺀 쪽 본문 → 정규화 → 개인정보 가림."""
    def outside(obj) -> bool:
        if "x0" not in obj or "top" not in obj:
            return True
        cx, cy = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
        return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)
    raw = (page.filter(outside) if boxes else page).extract_text() or ""
    return redact(normalize(raw))[0]


# ---------------------------------------------------------------- 검토 대기 파일
def review_queue(records: list[TableRecord]) -> list[dict]:
    return [r.summary() for r in records if r.verdict != PASS]


def write_review_queue(records: list[TableRecord], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"note": "REVIEW_PENDING/FAIL 표는 색인하지 않았다. 원문 쪽을 열어 사람이 확인한다. "
                    "PASS는 구조 검사 통과일 뿐 숫자 값의 정확성을 보증하지 않는다.",
            "tables": [r.summary() for r in records]}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
