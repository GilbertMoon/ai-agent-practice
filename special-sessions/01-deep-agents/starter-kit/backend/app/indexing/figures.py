"""(심화·선택) PDF 그림 추출 → 캡션 연결 → (사람이 검토한) 설명 → 색인 청크.

원칙
- 원문 사실(캡션, 쪽, 이미지 해시)과 AI가 만든 설명(ai_description)을 다른 필드에 둔다.
- 캡션은 규칙으로만 연결한다. 후보가 없거나 여럿이면 caption=None, caption_status=NEEDS_REVIEW(추측하지 않는다).
- 설명 제공자
  (a) FixtureDescriptionProvider — 기본. data/fixtures/figures/descriptions.json(사람이 이미지와 대조해 쓴 예시 설명).
  (b) OpenAIVisionProvider — 명시적으로 --vision-api를 줄 때만. OPENAI_API_KEY가 없으면 보내지 않는다.
      Vision 결과는 항상 UNVERIFIED로 시작한다(사람이 검토해 fixture에 VERIFIED로 옮겨야 색인됨).
- 색인: validation_status == VERIFIED인 설명만 넣는다. 캡션이 연결되지 않은 그림(NEEDS_REVIEW)은 색인하지 않는다.
    caption 모드: "[그림] <캡션>"
    vision 모드 : "[그림] <캡션> | 설명(AI 생성·검토됨): <설명>"  (검토된 설명이 없으면 caption 모드와 같은 텍스트)
  chunk_id = figure_id (예: D13-p002-f01), ordinal = 2000 + 그림 번호.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.indexing.chunker import Chunk, content_hash
from app.indexing.loader import normalize, redact
from app.indexing.tables import require_pdfplumber

FIGURE_ORDINAL_BASE = 2000
LINKED, NEEDS_REVIEW = "LINKED", "NEEDS_REVIEW"
UNVERIFIED, VERIFIED, REJECTED = "UNVERIFIED", "VERIFIED", "REJECTED"
CAPTION_PREFIXES = ("그림", "<그림", "[그림", "〈그림", "사진", "<사진", "[사진", "Figure", "Fig.")
FIXTURE_MODEL_LABEL = "reference-fixture (사람 검토용 예시 설명, 실제 Vision API 아님)"


@dataclass
class MinSize:
    width: float = 40.0         # pt. 이보다 작은 그림(아이콘·로고·장식)은 건너뛴다
    height: float = 40.0
    area: float = 4000.0


@dataclass
class FigureRecord:
    document_id: str
    page: int
    figure_no: int
    bbox: tuple[float, float, float, float]
    image_sha256: str
    source_url: str = ""
    # 원문에서 온 사실
    caption: str | None = None
    caption_status: str = NEEDS_REVIEW
    link_method: str | None = None             # prefix | label_below | None
    link_confidence: float = 0.0
    caption_candidates: list[str] = field(default_factory=list)
    caption_note: str = ""
    # AI가 만든 설명(원문 사실이 아님)
    ai_description: str | None = None
    description_model: str | None = None
    description_source: str | None = None      # fixture | vision_api | None
    validation_status: str = UNVERIFIED
    verified_by: str | None = None
    review_notes: str = ""

    @property
    def figure_id(self) -> str:
        return f"{self.document_id}-p{self.page:03d}-f{self.figure_no:02d}"

    def as_dict(self) -> dict:
        d = asdict(self)
        d["figure_id"] = self.figure_id
        d["bbox"] = [round(x, 1) for x in self.bbox]
        return d


# ---------------------------------------------------------------- 캡션 연결
@dataclass
class Line:
    x0: float
    top: float
    x1: float
    bottom: float
    text: str


def group_lines(words: list[dict], tol: float = 3.0) -> list[Line]:
    """단어 → 줄(같은 높이). 단어 사이가 많이 떨어지면(다른 그림 아래 라벨) 다른 줄로 나눈다."""
    out: list[Line] = []
    for w in sorted(words, key=lambda w: (round(w["top"] / tol), w["x0"])):
        last = out[-1] if out else None
        if last and abs(last.top - w["top"]) <= tol and w["x0"] - last.x1 <= 20:
            last.x1, last.bottom = max(last.x1, w["x1"]), max(last.bottom, w["bottom"])
            last.text += " " + w["text"]
        else:
            out.append(Line(w["x0"], w["top"], w["x1"], w["bottom"], w["text"]))
    return out


def _x_inside(line: Line, box: tuple, pad: float = 4.0) -> bool:
    cx = (line.x0 + line.x1) / 2
    return box[0] - pad <= cx <= box[2] + pad


def link_caption(box: tuple, lines: list[Line], other_boxes: list[tuple] = (),
                 max_prefix_gap: float = 40.0, max_label_gap: float = 14.0,
                 max_label_chars: int = 60) -> tuple[str | None, str, str | None, float, list[str], str]:
    """(caption, status, method, confidence, candidates, note). 애매하면 caption=None, NEEDS_REVIEW."""
    x0, top, x1, bottom = box

    def gap(ln: Line) -> float | None:
        if ln.top >= bottom - 3:
            return ln.top - bottom
        if ln.bottom <= top + 3:
            return top - ln.bottom
        return None

    pref = [ln for ln in lines if ln.text.strip().startswith(CAPTION_PREFIXES) and _x_inside(ln, box, 40)
            and (g := gap(ln)) is not None and -3 <= g <= max_prefix_gap]
    if len(pref) == 1:
        return pref[0].text.strip(), LINKED, "prefix", 0.9, [pref[0].text.strip()], ""
    if len(pref) > 1:
        return None, NEEDS_REVIEW, None, 0.0, [p.text.strip() for p in pref], "캡션 후보 여러 개(접두어)"
    below = [ln for ln in lines if _x_inside(ln, box) and ln.top >= bottom - 3 and ln.top - bottom <= max_label_gap
             and len(ln.text) <= max_label_chars]
    if not below:
        return None, NEEDS_REVIEW, None, 0.0, [], "캡션 후보 없음"
    nearest = min(below, key=lambda ln: ln.top)
    same_row = [ln for ln in below if abs(ln.top - nearest.top) <= 3]
    shared = [b for b in other_boxes if b != box and _x_inside(nearest, b) and 0 <= nearest.top - b[3] <= max_label_gap]
    if len(same_row) > 1 or shared:
        return None, NEEDS_REVIEW, None, 0.0, [ln.text for ln in same_row], "캡션 후보가 여러 그림·여러 줄에 걸침"
    return nearest.text.strip(), LINKED, "label_below", 0.6, [nearest.text.strip()], ""


# ---------------------------------------------------------------- 추출
def extract_figures(pdf_path: Path, document_id: str, source_url: str = "", min_size: MinSize | None = None,
                    pages: list[int] | None = None) -> tuple[list[FigureRecord], list[dict]]:
    """(그림 목록, 쪽별 요약). 너무 작은 장식 이미지는 건너뛰고 개수만 센다."""
    pdfplumber = require_pdfplumber()
    min_size = min_size or MinSize()
    figs: list[FigureRecord] = []
    page_info: list[dict] = []
    try:
        pdf = pdfplumber.open(str(pdf_path))
    except Exception as exc:  # noqa: BLE001
        return [], [{"page": 0, "error": f"PDF 열기 실패: {type(exc).__name__}"}]
    with pdf:
        for i, page in enumerate(pdf.pages, 1):
            if pages and i not in pages:
                continue
            kept, skipped, seen = [], 0, set()
            for im in page.images:
                box = (float(im["x0"]), float(im["top"]), float(im["x1"]), float(im["bottom"]))
                w, h = box[2] - box[0], box[3] - box[1]
                if w < min_size.width or h < min_size.height or w * h < min_size.area or box[3] < 0 or box[1] > page.height:
                    skipped += 1
                    continue
                key = tuple(round(x) for x in box)
                if key in seen:
                    continue
                seen.add(key)
                try:
                    raw = im["stream"].get_rawdata()
                except Exception:  # noqa: BLE001
                    raw = b""
                kept.append((box, hashlib.sha256(raw).hexdigest()))
            kept.sort(key=lambda k: (round(k[0][1]), k[0][0]))
            lines = group_lines(page.extract_words()) if kept else []
            boxes = [b for b, _ in kept]
            for n, (box, sha) in enumerate(kept, 1):
                cap, status, method, conf, cands, note = link_caption(box, lines, boxes)
                if cap:
                    cap = redact(normalize(cap))[0]
                figs.append(FigureRecord(document_id, i, n, box, sha, source_url, cap, status, method, conf, cands, note))
            page_info.append({"page": i, "figures": len(kept), "skipped_small": skipped})
    return figs, page_info


def render_png(pdf_path: Path, page: int, bbox: tuple, scale: float = 2.0) -> bytes:
    """그림 영역을 PNG로(Vision 전송용). pypdfium2는 pdfplumber와 함께 설치된다."""
    import io

    import pypdfium2 as pdfium  # noqa: PLC0415
    doc = pdfium.PdfDocument(str(pdf_path))
    img = doc[page - 1].render(scale=scale).to_pil()
    x0, top, x1, bottom = (v * scale for v in bbox)
    buf = io.BytesIO()
    img.crop((int(x0), int(top), int(x1), int(bottom))).save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- 설명 제공자
class DescriptionError(RuntimeError):
    pass


class VisionUnavailable(DescriptionError):
    pass


class FixtureDescriptionProvider:
    """오프라인 기본값: 사람이 이미지와 대조해 쓴 예시 설명(키: document_id + page + image_sha256)."""
    source = "fixture"

    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"descriptions": []}
        self.items = {(d["document_id"], int(d["page"]), d["image_sha256"]): d for d in data.get("descriptions", [])}

    def apply(self, fig: FigureRecord) -> bool:
        d = self.items.get((fig.document_id, fig.page, fig.image_sha256))
        if not d:
            return False
        fig.ai_description = d["description"]
        fig.description_model = d.get("description_model", FIXTURE_MODEL_LABEL)
        fig.description_source = "fixture"
        fig.validation_status = d.get("validation_status", UNVERIFIED)
        fig.verified_by = d.get("verified_by")
        fig.review_notes = d.get("review_notes", "")
        return True


VISION_PROMPT = ("산업안전 교육 자료의 그림입니다. 그림에 실제로 보이는 것만 한국어 3문장 이내로 설명하세요. "
                 "그림 안의 숫자·단위·표시(OK/NG, 동그라미 등)는 보이는 그대로 옮기고, 안 보이거나 불확실하면 '불확실'이라고 쓰세요. "
                 "추측·법령 해석은 쓰지 마세요.")


class OpenAIVisionProvider:
    """(선택·유료) OpenAI Chat Completions에 이미지를 보내 설명을 받는다. 테스트에서는 실행하지 않는다(MockTransport).

    - API 키가 없으면 VisionUnavailable(전송하지 않음).
    - 결과는 UNVERIFIED. 사람 검토 없이 색인되지 않는다.
    """
    source = "vision_api"
    URL = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str | None, model: str, transport=None, timeout: float = 60.0):
        if not api_key:
            raise VisionUnavailable("OPENAI_API_KEY가 없어 Vision API로 보내지 않습니다(.env 확인).")
        if not model:
            raise VisionUnavailable("Vision 모델 이름이 없습니다(SS01_VISION_MODEL 또는 CHAT_MODEL).")
        import httpx  # noqa: PLC0415
        self.model = model
        self.client = httpx.Client(transport=transport, timeout=timeout,
                                   headers={"Authorization": f"Bearer {api_key}"})
        self.calls = 0

    def describe(self, png: bytes, caption: str | None) -> str:
        content = [{"type": "text", "text": VISION_PROMPT + (f"\n캡션(원문): {caption}" if caption else "")},
                   {"type": "image_url",
                    "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}]
        try:
            r = self.client.post(self.URL, json={"model": self.model, "max_completion_tokens": 400,
                                                 "messages": [{"role": "user", "content": content}]})
            self.calls += 1
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001 — 실패는 '설명 없음'으로 처리한다
            raise DescriptionError(f"Vision 호출 실패: {type(exc).__name__}") from exc
        if not text or not text.strip():
            raise DescriptionError("Vision 응답이 비어 있음")
        return text.strip()

    def apply(self, fig: FigureRecord, png: bytes) -> bool:
        try:
            desc = self.describe(png, fig.caption)
        except DescriptionError as exc:
            fig.ai_description, fig.description_source = None, None
            fig.validation_status = UNVERIFIED
            fig.review_notes = str(exc)
            return False
        fig.ai_description = redact(normalize(desc))[0]
        fig.description_model = self.model
        fig.description_source = "vision_api"
        fig.validation_status = UNVERIFIED          # 사람이 검토하기 전에는 색인하지 않는다
        fig.verified_by = None
        return True


# ---------------------------------------------------------------- 색인 텍스트
def figure_text(fig: FigureRecord, mode: str = "caption") -> str | None:
    """색인할 텍스트. 캡션이 연결되지 않았으면 None(색인 안 함)."""
    if fig.caption_status != LINKED or not fig.caption:
        return None
    if mode == "vision" and fig.validation_status == VERIFIED and fig.ai_description:
        return f"[그림] {fig.caption} | 설명(AI 생성·검토됨): {fig.ai_description}"
    return f"[그림] {fig.caption}"


def figure_chunks(figs: list[FigureRecord], mode: str = "caption") -> list[Chunk]:
    if mode not in ("caption", "vision"):
        raise ValueError("mode는 caption 또는 vision")
    out = []
    for f in figs:
        t = figure_text(f, mode)
        if t:
            out.append(Chunk(chunk_id=f.figure_id, document_id=f.document_id, page=f.page,
                             ordinal=FIGURE_ORDINAL_BASE + f.figure_no, text=t, content_hash=content_hash(t)))
    return out


def is_ai_text(text: str) -> bool:
    return bool(re.search(r"설명\(AI 생성", text))
