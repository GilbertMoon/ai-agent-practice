"""출처 어댑터: 외부 피드를 읽어 RawNotice 목록으로 돌려준다(아직 EventIn이 아니다).

- RssSource(url)     : RSS 2.0 / Atom 1.0 피드를 HTTP GET으로 읽는다(인증 없음).
- FixtureSource(path): 오프라인 파일(data/fixtures/feeds/*.xml|*.json)을 읽는다. 네트워크 없음.

안전 장치(외부 응답은 신뢰하지 않는다)
- DOCTYPE·ENTITY 선언이 있으면 파싱하지 않고 거부한다(XXE·billion laughs 방지).
- 응답 크기 상한(기본 2 MB)을 넘으면 읽기를 멈추고 거부한다. 항목 수도 상한(기본 200)까지만 쓴다.
- 시간 제한, 재시도(최대 횟수·지수 백오프), 고정 User-Agent(개인 정보 없음).
- 시험에서는 httpx.MockTransport를 transport로 넣어 네트워크 없이 검증한다.
"""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol
from urllib.parse import urlsplit

import httpx

USER_AGENT = "SafetyMate-SS01-education"
MAX_BYTES = 2 * 1024 * 1024
MAX_ITEMS = 200
ATOM = "{http://www.w3.org/2005/Atom}"
DC = "{http://purl.org/dc/elements/1.1/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
_DTD = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_DECL = re.compile(rb"^\s*<\?xml[^>]*encoding\s*=\s*[\"']([A-Za-z0-9_\-]+)[\"'][^>]*\?>")


class FeedError(RuntimeError):
    """수집 실패. code는 짧은 분류(NETWORK, HTTP_503, TOO_LARGE, FORBIDDEN_DTD, PARSE_ERROR, EMPTY_FEED …)."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code


@dataclass
class RawNotice:
    """피드 항목 하나(원문 그대로, 정리 전). 모든 문자열은 신뢰하지 않는 외부 입력이다."""
    external_id: str                     # guid / Atom id / link (없으면 비어 있음 → normalize가 제목 해시로 대신)
    title: str = ""
    link: str = ""
    summary: str = ""                    # RSS description / Atom summary (HTML일 수 있음)
    content: str = ""                    # content:encoded / Atom content
    published: str = ""                  # 원문 문자열(pubDate, dc:date, Atom published)
    updated: str = ""                    # Atom updated (RSS에는 보통 없음)
    categories: list[str] = field(default_factory=list)


class Source(Protocol):
    kind: str
    url: str

    def fetch(self) -> list[RawNotice]: ...


# ---------------------------------------------------------------- 파싱
def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return "".join(el.itertext()).strip()


def _to_utf8(data: bytes) -> bytes:
    """expat이 모르는 인코딩(euc-kr 등) 선언이면 utf-8로 바꿔 준다."""
    m = _DECL.match(data)
    if not m:
        return data
    enc = m.group(1).decode("ascii").lower()
    if enc in ("utf-8", "utf8", "us-ascii", "ascii"):
        return data
    try:
        text = data.decode(enc)
    except (LookupError, UnicodeDecodeError) as exc:
        raise FeedError("PARSE_ERROR", f"지원하지 않는 인코딩 {enc}") from exc
    return re.sub(r"^\s*<\?xml[^>]*\?>", '<?xml version="1.0" encoding="utf-8"?>', text, count=1).encode("utf-8")


def parse_feed(data: bytes, max_items: int = MAX_ITEMS) -> list[RawNotice]:
    """RSS 2.0 또는 Atom 1.0 바이트를 RawNotice 목록으로. 형식이 다르면 FeedError."""
    if len(data) > MAX_BYTES:
        raise FeedError("TOO_LARGE", f"{len(data)} bytes")
    if _DTD.search(data):
        raise FeedError("FORBIDDEN_DTD", "DOCTYPE/ENTITY 선언이 있는 피드는 읽지 않습니다")
    try:
        root = ET.fromstring(_to_utf8(data))
    except ET.ParseError as exc:
        raise FeedError("PARSE_ERROR", str(exc)[:120]) from exc
    items: list[RawNotice] = []
    if root.tag == "rss" or root.tag.endswith("RDF"):
        channel = root.find("channel")
        nodes = (channel.findall("item") if channel is not None else []) or root.findall("{*}item")
        for it in nodes[:max_items]:
            link = _text(it.find("link"))
            items.append(RawNotice(
                external_id=_text(it.find("guid")) or link,
                title=_text(it.find("title")), link=link,
                summary=_text(it.find("description")), content=_text(it.find(f"{CONTENT}encoded")),
                published=_text(it.find("pubDate")) or _text(it.find(f"{DC}date")),
                updated=_text(it.find(f"{ATOM}updated")),
                categories=[_text(c) for c in it.findall("category") if _text(c)][:20]))
    elif root.tag == f"{ATOM}feed":
        for en in root.findall(f"{ATOM}entry")[:max_items]:
            link = ""
            for ln in en.findall(f"{ATOM}link"):
                if ln.get("rel", "alternate") == "alternate" and ln.get("href"):
                    link = ln.get("href", "")
                    break
            items.append(RawNotice(
                external_id=_text(en.find(f"{ATOM}id")) or link,
                title=_text(en.find(f"{ATOM}title")), link=link,
                summary=_text(en.find(f"{ATOM}summary")), content=_text(en.find(f"{ATOM}content")),
                published=_text(en.find(f"{ATOM}published")), updated=_text(en.find(f"{ATOM}updated")),
                categories=[c.get("term", "") for c in en.findall(f"{ATOM}category") if c.get("term")][:20]))
    else:
        raise FeedError("UNKNOWN_FORMAT", f"루트 요소 {root.tag[:40]}")
    if not items:
        raise FeedError("EMPTY_FEED", "항목이 0건입니다(형식 변경 또는 빈 응답 의심)")
    return items


def parse_json_fixture(data: bytes, max_items: int = MAX_ITEMS) -> list[RawNotice]:
    """오프라인 JSON 형식: {"items": [{"external_id", "title", "link", "summary", "published", "updated"}]}"""
    try:
        doc = json.loads(data.decode("utf-8"))
        rows = doc["items"]
        items = [RawNotice(**{k: (v if k == "categories" else str(v)) for k, v in r.items()
                              if k in RawNotice.__dataclass_fields__}) for r in rows[:max_items]]
    except (ValueError, KeyError, TypeError) as exc:
        raise FeedError("PARSE_ERROR", f"JSON 형식 오류 {type(exc).__name__}") from exc
    if not items:
        raise FeedError("EMPTY_FEED", "항목이 0건입니다")
    return items


def safe_url(url: str) -> str:
    """오류·로그에 남길 URL: 쿼리(키가 들어갈 수 있음)를 지운다."""
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}{p.path}" + ("?…" if p.query else "")


# ---------------------------------------------------------------- 어댑터
class RssSource:
    """RSS 2.0 / Atom 피드(HTTP GET, 인증 없음)."""
    kind = "rss"

    def __init__(self, url: str, *, timeout: float = 10.0, retries: int = 2, backoff: float = 1.0,
                 max_bytes: int = MAX_BYTES, max_items: int = MAX_ITEMS,
                 transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        if urlsplit(url).scheme not in ("http", "https"):
            raise ValueError("http(s) URL만 쓸 수 있습니다")
        self.url, self.timeout, self.retries, self.backoff = url, timeout, max(0, min(retries, 5)), backoff
        self.max_bytes, self.max_items, self.transport, self.sleep = max_bytes, max_items, transport, sleep

    def _get(self) -> bytes:
        with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=True, max_redirects=3,
                          headers={"User-Agent": USER_AGENT,
                                   "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"}) as c:
            with c.stream("GET", self.url) as r:
                if r.status_code >= 400:
                    raise FeedError(f"HTTP_{r.status_code}", safe_url(self.url))
                declared = r.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > self.max_bytes:
                    raise FeedError("TOO_LARGE", f"content-length {declared}")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > self.max_bytes:
                        raise FeedError("TOO_LARGE", f"> {self.max_bytes} bytes")
                return bytes(buf)

    def fetch(self) -> list[RawNotice]:
        last: FeedError | None = None
        for attempt in range(self.retries + 1):
            try:
                data = self._get()
                if not data.strip():
                    raise FeedError("EMPTY_RESPONSE", safe_url(self.url))
                return parse_feed(data, self.max_items)
            except httpx.HTTPError as exc:
                last = FeedError("NETWORK", f"{type(exc).__name__} {safe_url(self.url)}")
            except FeedError as exc:
                retryable = exc.code.startswith("HTTP_5") or exc.code in ("HTTP_429", "EMPTY_RESPONSE")
                if not retryable:
                    raise
                last = exc
            if attempt < self.retries:
                self.sleep(self.backoff * (2 ** attempt))       # 1s, 2s, 4s … (상한 retries ≤ 5)
        assert last is not None
        raise last


class FixtureSource:
    """오프라인 파일 출처. path는 .xml(RSS/Atom) 또는 .json."""
    kind = "fixture"

    def __init__(self, path: Path | str, max_items: int = MAX_ITEMS):
        self.path = Path(path)
        self.url = f"fixture:{self.path.name}"
        self.max_items = max_items

    def fetch(self) -> list[RawNotice]:
        if not self.path.is_file():
            raise FeedError("NOT_FOUND", self.path.name)
        if self.path.stat().st_size > MAX_BYTES:
            raise FeedError("TOO_LARGE", self.path.name)
        data = self.path.read_bytes()
        if self.path.suffix.lower() == ".json":
            return parse_json_fixture(data, self.max_items)
        return parse_feed(data, self.max_items)
