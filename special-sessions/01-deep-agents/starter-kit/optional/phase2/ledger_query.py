"""Read-only, owner-scoped ledger repository and constrained Korean query API."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import Protocol


class QueryRepository(Protocol):
    def query(self, owner: str, kind: str, now: int, event_id: str | None = None) -> list[dict]: ...


@dataclass(frozen=True)
class QueryIntent:
    kind: str
    event_id: str | None = None


class IntentClassifier:
    """Deterministic allowlist classifier; unknown text is rejected, never SQL."""
    def classify(self, question: str) -> QueryIntent:
        q = question.strip()
        if re.search(r'(승인해|승인하라|거절해|삭제|수정해|발송해|보내줘|UPDATE\b|DELETE\b|DROP\b)',q,re.I):
            raise ValueError('읽기 전용 조회만 지원합니다.')
        event = re.search(r'\b([A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)',q)
        if event and re.search(r'(이력|정정\s*전후|변경\s*전후)',q):
            return QueryIntent('history',event.group(1))
        if event and re.search(r'(이유|근거)',q):
            return QueryIntent('evidence',event.group(1))
        if re.search(r'(미승인|승인\s*대기|아직\s*승인하지\s*않은)',q):
            return QueryIntent('pending')
        if re.search(r'(어제|이전|지난).*(변경|정정)',q):
            return QueryIntent('changed')
        if '오늘' in q and re.search(r'(새로|신규|발생)',q):
            return QueryIntent('new')
        patterns = [
            ("new", r"오늘\s*(새로\s*)?(들어온|접수된)\s*(사건|이벤트)"),
            ("changed", r"(어제|이전|지난)\s*(대비|이후)?\s*(변경|정정)\s*(된)?\s*(사건|이벤트)"),
            ("pending", r"(승인|검토|미승인)\s*(대기|필요)\s*(목록|사건)?"),
            ("evidence", r"([A-Za-z0-9_-]+)\s*(판단|결정)\s*(이유|근거)"),
        ]
        for kind, pattern in patterns:
            match = re.search(pattern, q)
            if match:
                event_id = match.group(1) if kind == "evidence" else None
                return QueryIntent(kind, event_id)
        raise ValueError("지원하는 조회 질문이 아닙니다")


class SQLiteLedgerRepository:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def query(self, owner: str, kind: str, now: int, event_id: str | None = None) -> list[dict]:
        self.connection.execute("PRAGMA query_only=ON")
        base = "SELECT id,version,received,source,decision,reason FROM latest WHERE owner=?"
        args: list = [owner]
        day = now // 1440 * 1440
        if kind == "new":
            base += " AND received BETWEEN ? AND ?"
            args += [day, now]
        elif kind == "changed":
            base += " AND received BETWEEN ? AND ? AND EXISTS (SELECT 1 FROM ledger h WHERE h.owner=latest.owner AND h.id=latest.id AND h.version<latest.version AND h.received<?)"
            args += [day, now, day]
        elif kind == "pending":
            base += " AND decision='ACTION' AND expires>? AND id IN (SELECT id FROM ledger WHERE owner=? AND decision='ACTION')"
            args += [now, owner]
        elif kind == "evidence":
            if not event_id:
                return []
            base += " AND id=?"
            args += [event_id]
        else:
            raise ValueError("unsupported query kind")
        return [dict(row) for row in self.connection.execute(base + " ORDER BY id", args)]


class PostgresLedgerRepository:
    """Adapter for the starter-kit cp04 schema; accepts an injected DB facade.

    The facade must implement fetch_all(sql, params), matching app.db. Queries
    scope runs by user_id and join their exact event version and evidence rows.
    """
    def __init__(self, db):
        self.db = db

    def query(self, owner: str, kind: str, now: int = 0, event_id: str | None = None) -> list[dict]:
        if kind == "new":
            sql = """SELECT r.event_id id,r.event_version version,r.created_at received,e.payload->>'title' title,
                     r.decision,r.reason_code reason,NULL::text source FROM runs r JOIN events e
                     ON (e.event_id,e.version)=(r.event_id,r.event_version)
                     WHERE r.user_id=%s AND r.path<>'baseline' AND r.created_at>=date_trunc('day',now())
                     ORDER BY r.created_at DESC"""
            params = (owner,)
        elif kind == "changed":
            sql = """SELECT r.event_id id,r.event_version version,r.created_at received,e.payload->>'title' title,
                     r.decision,r.reason_code reason,NULL::text source FROM runs r JOIN events e
                     ON (e.event_id,e.version)=(r.event_id,r.event_version)
                     WHERE r.user_id=%s AND r.path<>'baseline' AND r.created_at>=date_trunc('day',now())
                     AND EXISTS(SELECT 1 FROM runs old WHERE old.user_id=r.user_id AND old.event_id=r.event_id
                     AND old.event_version<r.event_version AND old.created_at<date_trunc('day',now()))
                     ORDER BY r.created_at DESC"""
            params = (owner,)
        elif kind == "pending":
            sql = """SELECT r.event_id id,r.event_version version,r.created_at received,r.decision,r.reason_code reason,
                     a.status approval_status,NULL::text source FROM runs r JOIN approvals a USING(run_id)
                     WHERE r.user_id=%s AND a.user_id=%s AND a.status='PENDING_APPROVAL' ORDER BY r.created_at DESC"""
            params = (owner, owner)
        elif kind == "evidence":
            sql = """SELECT r.event_id id,r.event_version version,r.decision,r.reason_code reason,
                     r.decision_json->'evidence_ids' evidence_ids,
                     coalesce(json_agg(json_build_object('chunk_id',c.chunk_id,'page',c.page,'title',d.title))
                       FILTER(WHERE c.chunk_id IS NOT NULL),'[]'::json) evidence
                     FROM runs r LEFT JOIN evidence ev USING(run_id) LEFT JOIN chunks c USING(chunk_id)
                     LEFT JOIN documents d USING(document_id)
                     WHERE r.user_id=%s AND r.event_id=%s GROUP BY r.run_id ORDER BY r.event_version DESC LIMIT 1"""
            params = (owner, event_id)
        else:
            raise ValueError("unsupported query kind")
        return self.db.fetch_all(sql, params)


class LedgerQuery:
    def __init__(self, repository: QueryRepository, classifier: IntentClassifier | None = None):
        self.repository = repository
        self.classifier = classifier or IntentClassifier()

    def ask(self, authenticated_owner: str, question: str, now: int) -> list[dict]:
        if not authenticated_owner:
            raise PermissionError("authenticated owner is required")
        intent = self.classifier.classify(question)
        return self.repository.query(authenticated_owner, intent.kind, now, intent.event_id)
