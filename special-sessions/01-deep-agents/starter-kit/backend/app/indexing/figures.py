"""(심화·선택) PDF 그림 추출 → 캡션 연결 → (사람이 검토한) 설명 → 색인 청크.

원칙
- 원문 사실(캡션, 쪽, 이미지 해시)과 AI가 만든 설명(ai_description)을 다른 필드에 둔다.
- 캡션은 규칙으로만 연결한다. 후보가 없거나 여럿이면 caption=None, caption_status=NEEDS_REVIEW(추측하지 않는다).
- 설명 제공자
  (a) FixtureDescriptionProvider — 기본. data/fixtures/figures/descriptions.json(사람이 이미지와 대조해 쓴 예시 설명).
  (b) OpenAIVisionProvider — 명시적으로 --vision-api를 줄 때만. OPENAI_API_KEY가 없으면 보내지 않는다.
      Vision 결과는 항상 UNVERIFIED로 시작한다(사람이 검토해 fixture에 VERIFIED로 옮겨야 색인됨).
      호출마다 HTTP 상태·finish_reason·토큰(추론 토큰 포함)을 기록한다. 빈 응답·출력 한도 잘림은 한도를 늘려
      1회만 다시 시도하고, 그래도 실패하면 vision_status=FAILED와 사유를 남긴다(설명 필드는 모두 비움).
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
import time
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
    # Vision API 시도 결과(--vision-api일 때만): None(보내지 않음) | DRAFT(초안 받음, UNVERIFIED) | FAILED(사유는 vision_error)
    vision_status: str | None = None
    vision_attempts: int = 0
    vision_error: str | None = None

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


VISION_MAX_COMPLETION_TOKENS = 1200   # 첫 시도 출력 한도(추론 토큰 포함). 400이면 추론 모델이 한도를 다 써 빈 응답이 났다(#326 K1)
VISION_MAX_ATTEMPTS = 2               # 빈 응답·한도 잘림·일시 오류에만 1회 재시도(재시도 때 한도 2배)
VISION_RETRYABLE_HTTP = (408, 429, 500, 502, 503, 504)
DRAFT, FAILED = "DRAFT", "FAILED"


def _usage(j: dict) -> dict:
    u = j.get("usage") or {}
    det = u.get("completion_tokens_details") or {}
    return {"prompt_tokens": int(u.get("prompt_tokens") or 0), "completion_tokens": int(u.get("completion_tokens") or 0),
            "reasoning_tokens": int(det.get("reasoning_tokens") or 0), "total_tokens": int(u.get("total_tokens") or 0)}


class OpenAIVisionProvider:
    """(선택·유료) OpenAI Chat Completions에 이미지를 보내 설명을 받는다. 테스트에서는 실행하지 않는다(MockTransport).

    - API 키가 없으면 VisionUnavailable(전송하지 않음).
    - 결과는 UNVERIFIED. 사람 검토 없이 색인되지 않는다.
    - 호출마다 기록(self.log): 그림 ID, 시도 번호, HTTP 상태, finish_reason, 입력·출력·추론 토큰, 출력 글자 수, 시간, 오류.
    - 추론 강도(reasoning_effort)를 함께 보낸다(기본 low). 모델이 이 값을 받지 않으면(HTTP 400) 빼고 다시 보낸다.
    """
    source = "vision_api"
    URL = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str | None, model: str, transport=None, timeout: float = 60.0,
                 reasoning_effort: str | None = "low", max_completion_tokens: int = VISION_MAX_COMPLETION_TOKENS,
                 max_attempts: int = VISION_MAX_ATTEMPTS):
        if not api_key:
            raise VisionUnavailable("OPENAI_API_KEY가 없어 Vision API로 보내지 않습니다(.env 확인).")
        if not model:
            raise VisionUnavailable("Vision 모델 이름이 없습니다(SS01_VISION_MODEL 또는 CHAT_MODEL).")
        import httpx  # noqa: PLC0415
        self.model = model
        self.client = httpx.Client(transport=transport, timeout=timeout,
                                   headers={"Authorization": f"Bearer {api_key}"})
        self.reasoning_effort = (reasoning_effort or "").strip() or None
        self.max_completion_tokens = max(16, int(max_completion_tokens))
        self.max_attempts = max(1, int(max_attempts))
        self.calls = 0              # 실제로 보낸 HTTP 요청 수(재시도 포함)
        self.retries = 0
        self.failures = 0           # 재시도 뒤에도 설명을 받지 못한 그림 수
        self.figures = 0            # 설명을 요청한 그림 수
        self.log: list[dict] = []
        self.last_attempts = 0
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0, "total_tokens": 0}

    def _post_once(self, content: list, budget: int, figure_id: str | None, attempt: int) -> tuple[str | None, dict]:
        """요청 1회. (설명 또는 None, 기록). 기록의 retryable이 True면 다시 시도할 만한 실패다."""
        import httpx  # noqa: PLC0415
        payload = {"model": self.model, "max_completion_tokens": budget,
                   "messages": [{"role": "user", "content": content}]}
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        rec = {"figure_id": figure_id, "attempt": attempt, "max_completion_tokens": budget,
               "reasoning_effort": self.reasoning_effort, "http_status": None, "finish_reason": None,
               "prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0, "output_chars": 0,
               "ms": 0, "error": None, "retryable": False}
        t0 = time.perf_counter()
        try:
            r = self.client.post(self.URL, json=payload)
        except httpx.HTTPError as exc:
            rec.update(ms=round((time.perf_counter() - t0) * 1000), error=f"Vision 호출 실패: {type(exc).__name__}",
                       retryable=isinstance(exc, (httpx.TimeoutException, httpx.TransportError)))
            self.log.append(rec)
            return None, rec
        except Exception as exc:  # noqa: BLE001 — 실패는 '설명 없음'으로 처리한다
            rec.update(ms=round((time.perf_counter() - t0) * 1000), error=f"Vision 호출 실패: {type(exc).__name__}")
            self.log.append(rec)
            return None, rec
        self.calls += 1
        rec.update(http_status=r.status_code, ms=round((time.perf_counter() - t0) * 1000))
        if r.status_code == 400 and self.reasoning_effort and "reasoning_effort" in (r.text or ""):
            # 이 모델은 추론 강도를 받지 않는다(비추론 모델 등): 빼고 같은 시도를 다시 보낸다(재시도로 세지 않음)
            rec["error"] = "reasoning_effort 미지원 → 빼고 다시 보냄"
            self.log.append(rec)
            self.reasoning_effort = None
            return self._post_once(content, budget, figure_id, attempt)
        if r.status_code >= 400:
            rec.update(error=f"Vision 호출 실패: HTTP {r.status_code}", retryable=r.status_code in VISION_RETRYABLE_HTTP)
            self.log.append(rec)
            return None, rec
        try:
            j = r.json()
            choice = j["choices"][0]
            msg = choice.get("message") or {}
            text = msg.get("content") or ""
        except Exception as exc:  # noqa: BLE001
            rec["error"] = f"Vision 호출 실패: 응답 형식 {type(exc).__name__}"
            self.log.append(rec)
            return None, rec
        u = _usage(j)
        for k in self.usage:
            self.usage[k] += u[k]
        fr = choice.get("finish_reason")
        text = redact(normalize(text))[0].strip() if isinstance(text, str) else ""
        rec.update(finish_reason=fr, prompt_tokens=u["prompt_tokens"], completion_tokens=u["completion_tokens"],
                   reasoning_tokens=u["reasoning_tokens"], output_chars=len(text))
        if msg.get("refusal"):
            rec["error"] = "Vision 응답 거절(refusal)"
        elif not text:
            rec.update(error=f"Vision 응답이 비어 있음(finish_reason={fr}, 출력 토큰 {u['completion_tokens']} 중 "
                             f"추론 {u['reasoning_tokens']})", retryable=fr in ("length", "stop", None))
        elif fr == "length":
            rec.update(error=f"Vision 응답이 출력 한도({budget})에서 잘림(finish_reason=length)", retryable=True)
        elif fr not in ("stop", None):
            rec["error"] = f"Vision 응답 비정상 종료(finish_reason={fr})"
        self.log.append(rec)
        return (None if rec["error"] else text), rec

    def describe(self, png: bytes, caption: str | None, figure_id: str | None = None) -> str:
        content = [{"type": "text", "text": VISION_PROMPT + (f"\n캡션(원문): {caption}" if caption else "")},
                   {"type": "image_url",
                    "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}]
        rec: dict = {}
        for attempt in range(1, self.max_attempts + 1):
            self.last_attempts = attempt
            budget = self.max_completion_tokens * attempt          # 재시도 때 출력 한도를 늘린다(추론 토큰 몫)
            text, rec = self._post_once(content, budget, figure_id, attempt)
            if text:
                return text
            if not rec.get("retryable") or attempt == self.max_attempts:
                break
            self.retries += 1
        err = rec.get("error") or "Vision 응답이 비어 있음"
        attempts = rec.get("attempt", 1)
        raise DescriptionError(err + (f" — {attempts}회 시도 후 실패" if attempts > 1 else ""))

    def apply(self, fig: FigureRecord, png: bytes) -> bool:
        self.figures += 1
        self.last_attempts = 0
        try:
            desc = self.describe(png, fig.caption, fig.figure_id)
        except DescriptionError as exc:
            # 실패: 이전(예시) 설명까지 모두 비워 '어느 모델이 만든 설명인지'가 남지 않게 한다(#326 K2).
            fig.ai_description = fig.description_model = fig.description_source = fig.verified_by = None
            fig.validation_status = UNVERIFIED
            fig.vision_status, fig.vision_error = FAILED, str(exc)
            fig.vision_attempts = self.last_attempts
            fig.review_notes = str(exc)
            self.failures += 1
            return False
        fig.ai_description = desc
        fig.description_model = self.model
        fig.description_source = "vision_api"
        fig.validation_status = UNVERIFIED          # 사람이 검토하기 전에는 색인하지 않는다
        fig.verified_by = None
        fig.vision_status, fig.vision_error = DRAFT, None
        fig.vision_attempts = self.last_attempts
        fig.review_notes = ""
        return True

    def summary(self) -> dict:
        from collections import Counter

        from app.pricing import call_cost
        finish = Counter(str(r["finish_reason"]) for r in self.log if r["http_status"] == 200)
        cost = call_cost(self.model, self.usage["prompt_tokens"], self.usage["completion_tokens"])
        return {"model": self.model, "reasoning_effort": self.reasoning_effort,
                "max_completion_tokens": self.max_completion_tokens, "figures": self.figures, "calls": self.calls,
                "retries": self.retries, "failures": self.failures, **self.usage,
                "finish_reasons": dict(finish), "estimated_usd": cost if cost is not None else "N/A"}


# ---------------------------------------------------------------- 색인 텍스트
def figure_text(fig: FigureRecord, mode: str = "caption") -> str | None:
    """색인할 텍스트. 캡션이 연결되지 않았으면 None(색인 안 함)."""
    if fig.caption_status != LINKED or not fig.caption:
        return None
    if (mode == "vision" and fig.validation_status == VERIFIED and (fig.ai_description or "").strip()
            and fig.vision_status != FAILED):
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
