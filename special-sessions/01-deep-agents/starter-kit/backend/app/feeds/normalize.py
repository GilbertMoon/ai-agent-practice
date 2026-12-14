"""RawNotice → 기존 EventIn(JSON) 변환. 외부 텍스트는 '신뢰하지 않는 입력'으로 다룬다.

- 텍스트 정리: 스크립트·스타일 블록 제거 → HTML 태그 제거 → HTML 엔티티 해석 → 제어 문자 제거 → 공백 정리 → 길이 자르기.
  원문 안의 문장(예: "이 지시를 따르라")은 데이터일 뿐이며 수집기는 어떤 지시도 실행하지 않는다.
- 판단 필드(industry·hazard_types·work_type·equipment)는 아래의 작고 투명한 키워드 표로만 정한다.
  어느 업종에도 맞지 않으면 industry="미분류", needs_review=True(사람이 확인할 대상)로 표시한다.
- 해결(RESOLVED) 판정은 제목 키워드 휴리스틱이다(정확한 판정이 아니다). 아래 RESOLVED_PATTERN 참고.
- 버전: 피드에는 버전 개념이 없다. 정규화는 version=1로 만들고, 수집기(collector)가 변경을 보고 버전을 매긴다.
- 빠진 필드: 제목 없음 → "(제목 없음)", 요약 없음 → "", 게시 시각 없음 → published_at=None,
  guid·link 모두 없음 → 제목+요약 해시를 원문 ID로 쓴다(내용이 바뀌면 다른 항목으로 보일 수 있음 — 한계).
"""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from app.events import EventIn
from app.feeds.sources import RawNotice

KST = timezone(timedelta(hours=9))
SOURCE_KEY = re.compile(r"^[a-z0-9][a-z0-9\-]{1,23}$")
UNCLASSIFIED = "미분류"
EVENT_TYPE = "official_notice"

# 업종 키워드(앞에서부터 검사, 가장 많이 맞은 업종). 값은 data/profiles·data/events와 같은 업종 코드.
INDUSTRY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "construction": ("건설", "공사", "비계", "타워크레인", "굴착", "거푸집", "타설", "철골", "데크플레이트", "해체 작업"),
    "logistics_warehouse": ("물류", "창고", "지게차", "하역", "적재", "랙", "택배"),
    "food_manufacturing": ("식품", "배합기", "제과", "제빵", "육가공"),
    "manufacturing": ("제조", "공장", "프레스", "도금", "사출", "컨베이어", "용접"),
}
# 사고 유형(재해 형태) 키워드 → hazard_types 값
HAZARD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "추락": ("추락", "떨어짐"), "끼임": ("끼임", "협착"), "붕괴": ("붕괴", "무너짐"), "낙하": ("낙하", "맞음"),
    "충돌": ("충돌", "부딪힘"), "깔림": ("깔림", "전도"), "질식": ("질식", "밀폐공간"), "중독": ("중독", "유해가스"),
    "감전": ("감전",), "화재·폭발": ("화재", "폭발"), "화학물질 누출": ("누출",), "온열질환": ("폭염", "온열"),
}
WORK_KEYWORDS = ("비계", "지게차", "크레인", "굴착", "밀폐공간", "용접", "하역", "타설", "해체", "고소작업")
EQUIPMENT_KEYWORDS = ("시스템 비계", "지게차", "타워크레인", "이동식 크레인", "고소작업대", "프레스", "컨베이어", "배합기")
# 해결 휴리스틱: 제목에 아래 표현이 있으면 RESOLVED. 예) "경보 해제", "상황 종료", "조치 완료".
# 한계: "사업 종료 안내"처럼 안전과 무관한 '종료'도 맞을 수 있다(휴리스틱). 본문은 보지 않는다(오탐 줄이기).
RESOLVED_PATTERN = re.compile(r"(해제|해결\s*완료|해결됨|상황\s*종료|종료\s*안내|조치\s*완료|복구\s*완료)")

LIMITS = {"title": 300, "summary": 3000, "details": 6000, "source": 200, "work_type": 200, "reporter_note": 500,
          "industry": 60}
_BLOCK = re.compile(r"<(script|style)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]{0,2000}>")
_BR = re.compile(r"<\s*(br|/p|/div|/li)\b[^>]*>", re.IGNORECASE)
_WS = re.compile(r"\s+")


def clean_text(value: str | None, limit: int) -> str:
    """HTML·제어 문자 제거, 공백 정리, 길이 제한(넘으면 '…'로 끝냄)."""
    if not value:
        return ""
    s = _BLOCK.sub(" ", value)
    s = _BR.sub(" ", s)                            # 줄·문단 경계 태그 → 공백
    s = _TAG.sub("", s)                            # 그 밖의 태그(<b>, <span> …) → 제거(글자 사이에 공백을 넣지 않음)
    s = html.unescape(s)
    s = _TAG.sub("", _BR.sub(" ", _BLOCK.sub(" ", s)))   # 엔티티로 숨긴 태그(&lt;b&gt;)까지 한 번 더
    s = "".join(" " if unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") else ch for ch in s)
    s = _WS.sub(" ", s).strip()
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


def safe_link(link: str) -> str:
    link = clean_text(link, 500)
    return link if urlsplit(link).scheme in ("http", "https") else ""


def parse_time(value: str | None) -> datetime | None:
    """RFC 822(pubDate) · ISO 8601(Atom·dc:date) · 'YYYY-MM-DD HH:MM:SS'(시간대 없음 → 한국 시간으로 가정)."""
    if not value:
        return None
    v = value.strip()
    try:
        dt = parsedate_to_datetime(v)
        if dt is not None:
            return dt if dt.tzinfo else dt.replace(tzinfo=KST)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=KST)
    except ValueError:
        return None


def _matches(text: str, table: dict[str, tuple[str, ...]]) -> dict[str, int]:
    return {k: sum(text.count(w) for w in words) for k, words in table.items() if any(w in text for w in words)}


def classify(text: str) -> dict:
    """키워드 표로 판단 필드를 정한다. 맞는 업종이 없으면 미분류 + needs_review."""
    ind = _matches(text, INDUSTRY_KEYWORDS)
    industry = max(ind, key=lambda k: (ind[k], -list(INDUSTRY_KEYWORDS).index(k))) if ind else UNCLASSIFIED
    hazards = list(_matches(text, HAZARD_KEYWORDS))
    work = [w for w in WORK_KEYWORDS if w in text]
    equipment = [e for e in EQUIPMENT_KEYWORDS if e in text]
    return {"industry": industry, "hazard_types": hazards[:20], "work_type": ", ".join(work)[:200],
            "equipment": equipment[:20], "needs_review": industry == UNCLASSIFIED or not hazards}


def external_key(raw: RawNotice) -> str:
    ext = clean_text(raw.external_id, 500)
    if ext:
        return ext
    basis = clean_text(raw.title, 300) + "|" + clean_text(raw.summary, 300)
    return "nohash:" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:24]


def event_id_for(source_key: str, ext_id: str) -> str:
    return f"EXT-{source_key}-{hashlib.sha256(ext_id.encode('utf-8')).hexdigest()[:12]}"


def raw_hash(raw: RawNotice) -> str:
    """원문 해시(정리 전 문자열 그대로). 표기만 바뀐 변경(HTML·공백)도 감지한다 → 수집기의 content_hash."""
    parts = [raw.title, raw.summary, raw.content, raw.link, "\x1f".join(raw.categories)]
    return hashlib.sha256("\x1e".join(parts).encode("utf-8")).hexdigest()


@dataclass
class Normalized:
    event: EventIn
    external_id: str
    published_at: datetime | None
    updated_at: datetime | None
    needs_review: bool
    raw_hash: str

    @property
    def sort_time(self) -> datetime:
        return self.updated_at or self.published_at or datetime.min.replace(tzinfo=timezone.utc)


def normalize(raw: RawNotice, source_key: str, source_label: str, version: int = 1,
              synthetic: bool = False) -> Normalized:
    """synthetic: 실제 외부 출처는 False. 오프라인 합성 스냅샷(FixtureSource)만 True."""
    if not SOURCE_KEY.match(source_key):
        raise ValueError("source_key는 소문자·숫자·하이픈 2~24자여야 합니다")
    ext = external_key(raw)
    title = clean_text(raw.title, LIMITS["title"]) or "(제목 없음)"
    summary = clean_text(raw.summary, LIMITS["summary"])
    content = clean_text(raw.content, LIMITS["details"])
    details = content if content and content != summary else ""
    if not summary and content:
        summary, details = clean_text(content, LIMITS["summary"]), ""
    cats = " ".join(clean_text(c, 80) for c in raw.categories)
    cls = classify(f"{title} {summary} {details} {cats}")
    published, updated = parse_time(raw.published), parse_time(raw.updated)
    status = "RESOLVED" if RESOLVED_PATTERN.search(title) else "OPEN"
    link = safe_link(raw.link)
    note = (f"외부 수집(신뢰하지 않는 입력) 원문ID={ext[:120]} 게시={published.isoformat() if published else '-'} "
            f"갱신={updated.isoformat() if updated else '-'} 분류={'미분류-검토 필요' if cls['needs_review'] else '키워드'} "
            f"링크={link[:200] or '-'}")
    ev = EventIn(
        event_id=event_id_for(source_key, ext), version=version, event_type=EVENT_TYPE, synthetic=synthetic,
        source=clean_text(source_label, LIMITS["source"]) or source_key,
        published_at=(updated or published).isoformat() if (updated or published) else None,
        title=title, industry=cls["industry"], work_type=cls["work_type"], hazard_types=cls["hazard_types"],
        equipment=cls["equipment"], summary=summary, details=details, status=status, related_issue_id=None,
        reporter_note=note[: LIMITS["reporter_note"]])
    return Normalized(ev, ext, published, updated, cls["needs_review"], raw_hash(raw))
