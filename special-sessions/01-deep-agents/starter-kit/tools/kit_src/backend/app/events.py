"""이벤트 등록·해시·결정론적 사전 판단(pre-gate).

해시
- content_hash : 이벤트 본문 전체(식별자·버전·게시시각 제외)의 해시 → 다른 id로 재게시된 동일 내용 탐지.
- material_hash: 판단에 영향을 주는 필드만 공백·대소문자 정규화 후 해시 → 오탈자·비고 변경 같은 비본질 변경 탐지.

pre-gate(LLM 호출 없이 서버가 결정, 결과는 path='deterministic' 실행으로 기록)
1. 같은 (event_id, version)이 이미 이 사용자에 대해 처리됨  → 새 실행 없음(멱등, 기존 실행 반환)
2. 다른 event_id로 동일 내용(content_hash)이 이미 이 사용자에 대해 처리됨 → SILENT DUPLICATE_EVENT
3. 같은 event_id 이전 버전과 material_hash 동일                  → SILENT NON_MATERIAL_CHANGE
4. 이벤트 status=RESOLVED 이고 사용자의 해당 issue 평가가 RESOLVED → SILENT ALREADY_RESOLVED
그 밖에는 Deep Agent 실행(path='agent'). 같은 event_id의 본질적 정정이면 이전 버전 승인 대기를 SUPERSEDED 처리한다.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from app import db

MATERIAL_FIELDS = ("event_type", "title", "industry", "work_type", "hazard_types", "equipment", "summary",
                   "details", "status", "related_issue_id")
IDENTITY_FIELDS = ("event_id", "version", "published_at", "source", "reporter_note")
_WS = re.compile(r"\s+")


class EventIn(BaseModel):
    """이벤트 입력 스키마. 알 수 없는 필드는 거부한다."""
    model_config = {"extra": "forbid"}
    event_id: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.\-]+$")
    version: int = Field(ge=1, le=1000)
    event_type: str = Field(max_length=40)
    synthetic: bool = True
    source: str = Field(max_length=200)
    published_at: str | None = None
    title: str = Field(min_length=1, max_length=300)
    industry: str = Field(max_length=60)
    work_type: str = Field(default="", max_length=200)
    hazard_types: list[str] = Field(default_factory=list, max_length=20)
    equipment: list[str] = Field(default_factory=list, max_length=20)
    summary: str = Field(max_length=3000)
    details: str = Field(default="", max_length=6000)
    status: str = Field(default="OPEN", pattern=r"^(OPEN|RESOLVED)$")
    related_issue_id: str | None = Field(default=None, max_length=80)
    reporter_note: str | None = Field(default=None, max_length=500)

    @field_validator("hazard_types", "equipment")
    @classmethod
    def _short_items(cls, v: list[str]) -> list[str]:
        return [x[:80] for x in v]


def _norm(value):
    if isinstance(value, str):
        return _WS.sub(" ", value).strip().lower()
    if isinstance(value, list):
        return [_norm(x) for x in value]
    return value


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def content_hash(e: EventIn) -> str:
    data = e.model_dump()
    return _hash({k: _norm(v) for k, v in data.items() if k not in IDENTITY_FIELDS})


def material_hash(e: EventIn) -> str:
    data = e.model_dump()
    return _hash({k: _norm(data[k]) for k in MATERIAL_FIELDS})


def load_event_file(path: Path) -> EventIn:
    return EventIn.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass
class Registration:
    event: EventIn
    created: bool
    content_hash: str
    material_hash: str


def register(e: EventIn, source_file: str | None = None) -> Registration:
    """(event_id, version) 단위로 저장. 같은 키가 다른 내용으로 다시 오면 거부한다(버전 번호 재사용 금지)."""
    ch, mh = content_hash(e), material_hash(e)
    # 동시 등록 경합: INSERT … ON CONFLICT DO NOTHING으로 한 건만 생성되고, 나머지는 기존 행과 내용을 비교한다.
    with db.transaction() as c:
        # 사건 단위 잠금: 승인 실행 직전 재확인(approvals.execute_review_request)과 새 버전 등록이 한 순서로만 일어난다.
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"event|{e.event_id}",))
        inserted = c.execute("""INSERT INTO events (event_id, version, content_hash, material_hash, event_type, payload, source_file)
                                VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (event_id, version) DO NOTHING RETURNING event_id""",
                             (e.event_id, e.version, ch, mh, e.event_type, db.json_param(e.model_dump()), source_file)).fetchone()
        if inserted:
            return Registration(e, True, ch, mh)
        row = c.execute("SELECT content_hash FROM events WHERE event_id=%s AND version=%s", (e.event_id, e.version)).fetchone()
    if row["content_hash"] != ch:
        raise ValueError("EVENT_VERSION_CONFLICT: 같은 event_id·version에 다른 내용이 등록되어 있습니다. version을 올리세요.")
    return Registration(e, False, ch, mh)


def get_event(event_id: str, version: int | None = None) -> dict | None:
    if version is None:
        return db.fetch_one("SELECT * FROM events WHERE event_id=%s ORDER BY version DESC LIMIT 1", (event_id,))
    return db.fetch_one("SELECT * FROM events WHERE event_id=%s AND version=%s", (event_id, version))


def latest_version(event_id: str) -> int | None:
    row = db.fetch_one("SELECT max(version) AS v FROM events WHERE event_id=%s", (event_id,))
    return row["v"] if row else None


@dataclass
class GateResult:
    path: str                     # 'existing' | 'deterministic' | 'agent'
    decision: str | None = None
    reason_code: str | None = None
    reason_summary: str | None = None
    existing_run_id: str | None = None
    previous: dict | None = None
    duplicate_of: str | None = None


# ---------------------------------------------------------------- pre_gate가 쓰는 조회(제공)
def _existing_run(conn, user_id: str, e: EventIn, retry_failed: bool = False,
                  renew_expired: bool = False) -> dict | None:
    """이 사용자가 같은 (event_id, version)을 이미 처리한 실행. 실패하지 않은 실행을 우선한다.
    retry_failed=True(명시적 재시도)면 실패(FAILED) 실행은 없는 것으로 본다(기록은 그대로 남는다).
    단, 검토 요청이 이미 Mock Outbox에 기록됐거나 승인이 EXECUTED인 실패 실행(발송 여부 미확정 포함)은
    중복 발송을 막기 위해 재시도 대상이 아니다.
    renew_expired=True(새 사례 만들기)면 승인 요청이 만료되어 닫힌 실행도 없는 것으로 본다(만료 기록은 남는다)."""
    return conn.execute("""SELECT run_id FROM runs WHERE user_id=%s AND event_id=%s AND event_version=%s
                           AND path <> 'baseline'
                           AND (%s = false OR status <> 'FAILED'
                                OR EXISTS (SELECT 1 FROM outbox o WHERE o.run_id = runs.run_id)
                                OR EXISTS (SELECT 1 FROM approvals ap WHERE ap.run_id = runs.run_id
                                           AND ap.status = 'EXECUTED'))
                           AND (%s = false OR closed_reason IS DISTINCT FROM 'APPROVAL_EXPIRED')
                           ORDER BY (status = 'FAILED'), created_at DESC LIMIT 1""",
                        (user_id, e.event_id, e.version, retry_failed, renew_expired)).fetchone()


def _duplicate_of(conn, user_id: str, reg: Registration) -> dict | None:
    """이 사용자가 처리한 '다른 event_id' 중 본문(content_hash)이 같은 이벤트(재게시)."""
    return conn.execute("""SELECT r.run_id, r.event_id FROM runs r JOIN events ev
                             ON ev.event_id = r.event_id AND ev.version = r.event_version
                           WHERE r.user_id=%s AND ev.content_hash=%s AND r.event_id <> %s AND r.path <> 'baseline'
                             AND (r.status <> 'FAILED'
                                  OR EXISTS (SELECT 1 FROM outbox o WHERE o.run_id = r.run_id)
                                  OR EXISTS (SELECT 1 FROM approvals ap WHERE ap.run_id = r.run_id
                                             AND ap.status = 'EXECUTED'))
                           ORDER BY r.created_at LIMIT 1""", (user_id, reg.content_hash, reg.event.event_id)).fetchone()


def _previous_state(conn, user_id: str, e: EventIn) -> dict | None:
    """이 사용자의 같은 event_id 이전 처리 상태(last_version, material_hash, last_decision …). 없으면 None."""
    row = conn.execute("SELECT * FROM user_event_state WHERE user_id=%s AND event_id=%s",
                       (user_id, e.event_id)).fetchone()
    return dict(row) if row else None


def _resolved_assessment(conn, user_id: str, e: EventIn) -> dict | None:
    """이벤트가 RESOLVED이고 이 사용자의 관련 기존 평가(issue_key)도 RESOLVED이면 그 평가."""
    if e.status != "RESOLVED" or not e.related_issue_id:
        return None
    a = conn.execute("SELECT status, title FROM assessments WHERE user_id=%s AND issue_key=%s",
                     (user_id, e.related_issue_id)).fetchone()
    return a if a and a["status"] == "RESOLVED" else None


def pre_gate(conn, user_id: str, reg: Registration, retry_failed: bool = False,
             renew_expired: bool = False) -> GateResult:
    """사용자별 이전 상태를 보고 결정론적으로 판단할 수 있는 경우를 처리한다. conn은 잠금이 걸린 트랜잭션.
    retry_failed=True: 같은 버전의 실패 실행을 명시적으로 다시 시도(실패 기록은 남긴다).
    renew_expired=True: 승인 요청이 만료된 같은 버전을 새 사례로 다시 분석(만료 기록은 남긴다)."""
    e = reg.event
    existing = _existing_run(conn, user_id, e, retry_failed, renew_expired)
    if existing:                                          # 같은 버전 재수신 → 새 실행 없음(멱등)
        return GateResult("existing", existing_run_id=str(existing["run_id"]))
#@@TODO 3-1
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 3-1] 이벤트 사전 판단(LLM 호출 0): 아래 4가지면 서버가 바로 SILENT로 끝낸다. 위에서부터 순서대로 검사한다.
    #
    #   ① 다른 event_id로 같은 본문을 이미 처리함(재게시)   → SILENT / DUPLICATE_EVENT
    #   ② 같은 event_id의 새 버전인데 판단에 영향을 주는 필드(material_hash)가 그대로 → SILENT / NON_MATERIAL_CHANGE
    #   ③ 이미 더 최신 버전을 처리함(늦게 도착한 옛 버전)   → SILENT / STALE_VERSION
    #   ④ 해결 공지이고 담당자의 관련 평가도 이미 해결됨      → SILENT / ALREADY_RESOLVED
    #   그 밖에는 Deep Agent가 판단한다 → GateResult("agent", previous=이전 상태)
    #   (같은 event_id의 새 버전이고 material_hash가 바뀌었으면 '실질 정정'이라 agent로 간다.)
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸). 조회 함수 4개(_duplicate_of 등)는 위에 이미 있다.
    #
    #     dup = _duplicate_of(conn, user_id, reg)
    #     if dup:
    #         return GateResult("deterministic", "SILENT", "DUPLICATE_EVENT",
    #                           f"동일 내용의 이벤트 {dup['event_id']}를 이미 처리했습니다(재게시로 판단).",
    #                           duplicate_of=dup["event_id"])
    #     prev = _previous_state(conn, user_id, e)
    #     if prev and prev["last_version"] < e.version and prev["material_hash"] == reg.material_hash:
    #         return GateResult("deterministic", "SILENT", "NON_MATERIAL_CHANGE",
    #                           f"v{prev['last_version']} 대비 판단에 영향을 주는 내용 변경이 없습니다(표기·비고 변경).",
    #                           previous=prev)
    #     if prev and prev["last_version"] > e.version:
    #         return GateResult("deterministic", "SILENT", "STALE_VERSION",
    #                           f"이미 더 최신 버전 v{prev['last_version']}을 처리했습니다.", previous=prev)
    #     resolved = _resolved_assessment(conn, user_id, e)
    #     if resolved:
    #         return GateResult("deterministic", "SILENT", "ALREADY_RESOLVED",
    #                           f"관련 이슈 '{resolved['title']}'는 이미 해결(RESOLVED) 상태이며 이벤트도 해결 상태입니다.",
    #                           previous=prev)
    #     return GateResult("agent", previous=prev)
    #
    # 확인: .\scripts\check-step.ps1 -Step 3 -Todo 3-1
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 3-1] events.py의 pre_gate에서 중복·비실질 변경·이전 버전·해결됨 규칙을 구현하세요.")
#@@SOLUTION
    # [TODO 3-1] 완료: 재게시 → 비실질 변경 → 옛 버전 → 해결됨 순서로 검사, 나머지는 Agent
    dup = _duplicate_of(conn, user_id, reg)
    if dup:
        return GateResult("deterministic", "SILENT", "DUPLICATE_EVENT",
                          f"동일 내용의 이벤트 {dup['event_id']}를 이미 처리했습니다(재게시로 판단).",
                          duplicate_of=dup["event_id"])
    prev = _previous_state(conn, user_id, e)
    if prev and prev["last_version"] < e.version and prev["material_hash"] == reg.material_hash:
        return GateResult("deterministic", "SILENT", "NON_MATERIAL_CHANGE",
                          f"v{prev['last_version']} 대비 판단에 영향을 주는 내용 변경이 없습니다(표기·비고 변경).",
                          previous=prev)
    if prev and prev["last_version"] > e.version:
        return GateResult("deterministic", "SILENT", "STALE_VERSION",
                          f"이미 더 최신 버전 v{prev['last_version']}을 처리했습니다.", previous=prev)
    resolved = _resolved_assessment(conn, user_id, e)
    if resolved:
        return GateResult("deterministic", "SILENT", "ALREADY_RESOLVED",
                          f"관련 이슈 '{resolved['title']}'는 이미 해결(RESOLVED) 상태이며 이벤트도 해결 상태입니다.",
                          previous=prev)
    return GateResult("agent", previous=prev)
#@@END
