"""수집기: 출처를 한 번 읽고(collect_once) 항목별 변경을 분류해 DB에 기록한다. 상태는 DB에만 있다(재시작 안전).

항목 분류(같은 출처의 같은 원문 ID 기준, 최신 기록과 비교)
  BASELINE     첫 수집(기준선): 지금 목록에 있는 항목은 '이미 본 것'으로 기록만 한다(알림 폭주 방지).
  NEW          처음 보는 항목                                   → 이벤트 v1 등록 (+ 선택: 사용자 전달)
  DUPLICATE    원문 해시가 최신 기록과 같음                     → 아무것도 하지 않음(마지막 확인 시각만 갱신)
  STALE        예전 버전의 원문이 다시 옴 / 갱신 시각이 더 이전 → 무시
  NON_MATERIAL 원문은 바뀌었지만 판단 필드(material_hash)는 같음(HTML·공백 등 표기 변경)
               → 새 버전을 등록해 이력은 남기되 전달하지 않는다(모델 호출 0).
                 혹시 전달되더라도 기존 pre_gate가 NON_MATERIAL_CHANGE(SILENT)로 끝낸다.
  MATERIAL     판단 필드가 바뀜(본질 정정)                     → version+1 등록 (+ 선택: 전달)
  RESOLVED     MATERIAL 중 제목 휴리스틱으로 OPEN→RESOLVED      → version+1 등록 (+ 선택: 전달)

실패(네트워크·HTTP 오류·빈 응답·형식 변경·파싱 오류): 이전 상태와 이력은 그대로 두고 consecutive_failures를
늘리고 last_error(비밀 값 없음)를 기록한다. 기준선도 성공한 수집에서만 완료로 표시한다.

전달(dispatch)은 기본으로 꺼져 있다. 켜면 기존 runs.submit_event(사용자별 pre_gate: 멱등·중복·비실질·해결)를 그대로 쓴다.
전달은 기록 후에 하고(feed_items.dispatch_result='PENDING'), 중간에 끊기면 다음 수집 때 PENDING을 다시 전달한다
(submit_event가 같은 사용자·같은 버전을 멱등 처리하므로 두 번 실행되지 않는다).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timezone
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from app import db
from app.config import DATA_DIR
from app.events import EventIn, content_hash, material_hash, register
from app.feeds.normalize import Normalized, normalize
from app.feeds.sources import FeedError, FixtureSource, RssSource, safe_url

FIXTURE_DIR = DATA_DIR / "fixtures" / "feeds"
DISPATCH_KINDS = ("NEW", "MATERIAL", "RESOLVED")
# 모델을 부르기 전에 멈추는 오류: 전달을 PENDING으로 남겨 다음 수집 때 다시 시도한다(그 밖의 오류는 ERROR로 끝).
RETRYABLE_DISPATCH = ("NotImplementedError", "IndexNotReady", "QueueFull", "LeaseUnavailable")
_SECRETISH = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|Bearer\s+\S+|postgres(?:ql)?://\S+|serviceKey=[^&\s]+)", re.I)


@dataclass(frozen=True)
class SourceSpec:
    key: str
    url: str
    label: str
    real: bool          # True = 실제 외부 요청


# 실제 출처(인증 불필요, 공식 RSS). 조사 근거: docs/advanced/EXTERNAL_NOTICE_SOURCES.md
REAL_SOURCES: dict[str, SourceSpec] = {
    "moel-notice": SourceSpec("moel-notice", "https://www.moel.go.kr/rss/notice.do",
                              "고용노동부 알려드립니다 RSS (moel.go.kr)", True),
    "moel-lawinfo": SourceSpec("moel-lawinfo", "https://www.moel.go.kr/rss/lawinfo.do",
                               "고용노동부 입법·행정예고 RSS (moel.go.kr)", True),
}
FIXTURE_LABEL = "합성 공지 피드(교육용, 실제 공지 아님)"


def fixture_snapshot(n: int) -> Path:
    return FIXTURE_DIR / f"snapshot_{n}.xml"


def fixture_snapshot_count() -> int:
    return len(list(FIXTURE_DIR.glob("snapshot_*.xml")))


@dataclass
class CycleResult:
    counts: dict = field(default_factory=lambda: {k: 0 for k in (
        "baseline", "new", "non_material", "material", "resolved", "duplicate", "stale", "invalid", "failures",
        "dispatched", "dispatch_errors")})
    items: list[dict] = field(default_factory=list)       # event_id·version·kind(본문 없음)
    error: str | None = None
    baseline: bool = False

    @property
    def changed(self) -> int:
        return self.counts["non_material"] + self.counts["material"] + self.counts["resolved"]


def _safe(msg: str) -> str:
    return _SECRETISH.sub("[REDACTED]", msg)[:300]


class Collector:
    def __init__(self, source, source_key: str, label: str, *, dispatch_user: str | None = None,
                 include_recent: int = 0, submit: Callable | None = None):
        self.source, self.key, self.label = source, source_key, label
        self.dispatch_user, self.include_recent = dispatch_user, max(0, include_recent)
        self._submit = submit

    # ------------------------------------------------------------ 상태
    def _ensure_source(self) -> None:
        db.execute("""INSERT INTO feed_sources (source_key, url, kind) VALUES (%s,%s,%s)
                      ON CONFLICT (source_key) DO UPDATE SET url=EXCLUDED.url, kind=EXCLUDED.kind, updated_at=now()""",
                   (self.key, safe_url(self.source.url) if self.source.kind == "rss" else self.source.url,
                    self.source.kind))

    def _record_failure(self, err: FeedError | Exception, res: CycleResult) -> CycleResult:
        msg = _safe(str(err))
        db.execute("""UPDATE feed_sources SET consecutive_failures = consecutive_failures + 1, last_error=%s,
                      last_attempt_at=now(), updated_at=now() WHERE source_key=%s""", (msg, self.key))
        res.counts["failures"] += 1
        res.error = msg
        return res

    def state(self) -> dict | None:
        return db.fetch_one("SELECT * FROM feed_sources WHERE source_key=%s", (self.key,))

    # ------------------------------------------------------------ 수집 1회
    def collect_once(self) -> CycleResult:
        res = CycleResult()
        self._ensure_source()
        try:
            raws = self.source.fetch()
        except FeedError as exc:
            return self._record_failure(exc, res)
        except Exception as exc:  # noqa: BLE001 — 예상 못 한 오류도 상태를 지우지 않고 실패로 센다
            return self._record_failure(FeedError("UNEXPECTED", type(exc).__name__), res)
        items: dict[str, Normalized] = {}
        for raw in raws:
            try:
                n = normalize(raw, self.key, self.label, synthetic=self.source.kind == "fixture")
            except (ValidationError, ValueError):
                res.counts["invalid"] += 1
                continue
            items.setdefault(n.external_id, n)          # 한 응답 안의 같은 ID는 첫 항목만
        if not items:
            return self._record_failure(FeedError("NO_VALID_ITEMS", f"{len(raws)}건 모두 변환 실패"), res)

        with db.transaction() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"ss01:feed:{self.key}",))
            src = c.execute("SELECT baseline_done FROM feed_sources WHERE source_key=%s FOR UPDATE",
                            (self.key,)).fetchone()
            res.baseline = not src["baseline_done"]
            recent = set()
            if res.baseline and self.include_recent:
                recent = {n.external_id for n in sorted(items.values(), key=lambda x: x.sort_time,
                                                        reverse=True)[: self.include_recent]}
            for n in items.values():
                self._process(c, n, res, recent)
            times = [n.sort_time for n in items.values() if n.updated_at or n.published_at]
            cursor = max(times).astimezone(timezone.utc).isoformat() if times else None   # UTC로 맞춰 문자열 비교
            c.execute("""UPDATE feed_sources SET last_success_at=now(), last_attempt_at=now(), consecutive_failures=0,
                           last_error=NULL, baseline_done=true, updated_at=now(),
                           last_cursor = CASE WHEN %s::text IS NULL THEN last_cursor
                                              WHEN last_cursor IS NULL OR last_cursor < %s::text THEN %s::text
                                              ELSE last_cursor END
                         WHERE source_key=%s""", (cursor, cursor, cursor, self.key))
        self._dispatch_pending(res)
        return res

    def _classify(self, c, n: Normalized, mh: str, baseline: bool, recent: set) -> str:
        rows = c.execute("""SELECT version, content_hash, material_hash, status, updated_at FROM feed_items
                            WHERE source_key=%s AND external_id=%s ORDER BY version""",
                         (self.key, n.external_id)).fetchall()
        if not rows:
            return "BASELINE" if baseline and n.external_id not in recent else "NEW"
        latest = rows[-1]
        if n.raw_hash == latest["content_hash"]:
            return "DUPLICATE"
        if any(r["content_hash"] == n.raw_hash for r in rows[:-1]):
            return "STALE"                                   # 예전 버전 원문이 다시 옴
        if n.updated_at and latest["updated_at"] and n.updated_at < latest["updated_at"]:
            return "STALE"                                   # 갱신 시각이 이미 본 것보다 이전
        if mh == latest["material_hash"]:
            return "NON_MATERIAL"
        if n.event.status == "RESOLVED" and latest["status"] != "RESOLVED":
            return "RESOLVED"
        return "MATERIAL"

    def _pick_version(self, c, n: Normalized) -> int:
        """feed_items 최신 버전 + 1. 이전 수집이 이벤트 등록 직후 끊겨 같은 번호가 events에 남아 있으면
        내용이 같을 때만 그 번호를 쓰고, 다르면 다음 번호로 넘어간다(버전 번호 재사용 금지 규칙 준수)."""
        row = c.execute("SELECT max(version) AS v FROM feed_items WHERE source_key=%s AND external_id=%s",
                        (self.key, n.external_id)).fetchone()
        v = (row["v"] or 0) + 1
        ch = content_hash(n.event)
        while True:
            ev = c.execute("SELECT content_hash FROM events WHERE event_id=%s AND version=%s",
                           (n.event.event_id, v)).fetchone()
            if ev is None or ev["content_hash"] == ch:
                return v
            v += 1

    def _process(self, c, n: Normalized, res: CycleResult, recent: set) -> None:
        mh = material_hash(n.event)
        kind = self._classify(c, n, mh, res.baseline, recent)
        if kind == "DUPLICATE":
            c.execute("""UPDATE feed_items SET last_seen_at=now(), updated_at=coalesce(%s, updated_at)
                         WHERE source_key=%s AND external_id=%s
                           AND version=(SELECT max(version) FROM feed_items WHERE source_key=%s AND external_id=%s)""",
                      (n.updated_at, self.key, n.external_id, self.key, n.external_id))
            res.counts["duplicate"] += 1
            return
        if kind == "STALE":
            res.counts["stale"] += 1
            res.items.append({"event_id": n.event.event_id, "version": None, "kind": kind})
            return
        version = self._pick_version(c, n)
        ev = n.event.model_copy(update={"version": version})
        register(ev, source_file=None)                       # (event_id, version) 단위 저장 — 판단 실행과는 별개
        dispatch = bool(self.dispatch_user) and kind in DISPATCH_KINDS
        c.execute("""INSERT INTO feed_items (source_key, external_id, event_id, version, content_hash, material_hash,
                                             published_at, updated_at, status, change_kind, needs_review,
                                             dispatched_to, dispatch_result)
                     VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (self.key, n.external_id, ev.event_id, version, n.raw_hash, mh, n.published_at, n.updated_at,
                   ev.status, kind, n.needs_review, self.dispatch_user if dispatch else None,
                   "PENDING" if dispatch else None))
        res.counts[kind.lower()] += 1
        res.items.append({"event_id": ev.event_id, "version": version, "kind": kind, "needs_review": n.needs_review})

    # ------------------------------------------------------------ 전달(선택)
    def _submit_fn(self):
        if self._submit is None:
            from app.runs import submit_event          # 무거운 의존성은 전달할 때만 불러온다
            self._submit = submit_event
        return self._submit

    def _dispatch_pending(self, res: CycleResult) -> None:
        rows = db.fetch_all("""SELECT f.external_id, f.version, f.dispatched_to, e.payload FROM feed_items f
                               JOIN events e ON e.event_id=f.event_id AND e.version=f.version
                               WHERE f.source_key=%s AND f.dispatch_result='PENDING' ORDER BY f.first_seen_at, f.version""",
                            (self.key,))
        for r in rows:
            ev = EventIn.model_validate(r["payload"])
            try:
                out = self._submit_fn()(r["dispatched_to"], ev, source_file=None, run_async=False)
                run = db.fetch_one("SELECT status, decision, reason_code FROM runs WHERE run_id=%s",
                                   (out.get("run_id"),)) or {}
                result = (f"{out.get('path')} {run.get('status')}/{run.get('decision') or '-'}"
                          f"/{run.get('reason_code') or '-'}" + ("" if out.get("created") else " (기존 실행)"))
                res.counts["dispatched"] += 1
            except Exception as exc:  # noqa: BLE001 — 전달 실패는 기록만(수집 상태는 이미 저장됨)
                result = "ERROR " + _safe(f"{type(exc).__name__}: {exc}")[:180]
                res.counts["dispatch_errors"] += 1
            stored = result
            if result.startswith("ERROR ") and result.split(":")[0][6:] in RETRYABLE_DISPATCH:
                stored = "PENDING"      # 모델 호출 전에 멈춘 오류(미구현 TODO·색인 미준비·큐 가득) → 다음 수집 때 다시 전달
            db.execute("UPDATE feed_items SET dispatch_result=%s WHERE source_key=%s AND external_id=%s AND version=%s",
                       (stored, self.key, r["external_id"], r["version"]))
            hit = False
            for it in res.items:
                if it["event_id"] == ev.event_id and it["version"] == ev.version:
                    it["dispatch"], hit = result, True
            if not hit:                 # 이전 수집에서 남은 PENDING 재전달
                res.items.append({"event_id": ev.event_id, "version": ev.version, "kind": "RETRY", "dispatch": result})


def build_collector(source_key: str, *, snapshot: int = 1, dispatch_user: str | None = None,
                    include_recent: int = 0, transport=None) -> tuple[Collector, SourceSpec | None]:
    """CLI용: 'fixture'(오프라인 스냅샷) 또는 REAL_SOURCES 키."""
    if source_key == "fixture":
        return Collector(FixtureSource(fixture_snapshot(snapshot)), "fixture", FIXTURE_LABEL,
                         dispatch_user=dispatch_user, include_recent=include_recent), None
    spec = REAL_SOURCES.get(source_key)
    if spec is None:
        raise KeyError(source_key)
    return Collector(RssSource(spec.url, transport=transport), spec.key, spec.label,
                     dispatch_user=dispatch_user, include_recent=include_recent), spec
