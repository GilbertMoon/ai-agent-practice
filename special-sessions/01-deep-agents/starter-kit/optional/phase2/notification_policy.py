"""Approval-aware, idempotent notification policy backed by a mock outbox."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol


class ApprovalReader(Protocol):
    def status(self, owner: str, event_id: str, version: int) -> str: ...


@dataclass(frozen=True)
class Notice:
    owner: str
    event_id: str
    version: int
    kind: str


class NotificationPolicy:
    def __init__(self, path: str | Path, approval_reader: ApprovalReader | None = None, *,
                 clock: Callable[[], float] | None = None):
        self.clock = clock
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.approval_reader = approval_reader
        self.db.executescript("""CREATE TABLE IF NOT EXISTS notification_events(
            owner TEXT NOT NULL,event_id TEXT NOT NULL,version INTEGER NOT NULL,
            decision TEXT NOT NULL,urgent INTEGER NOT NULL,expires_at REAL NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            PRIMARY KEY(owner,event_id,version));
            CREATE TABLE IF NOT EXISTS notification_outbox(
            owner TEXT NOT NULL,event_id TEXT NOT NULL,version INTEGER NOT NULL,
            kind TEXT NOT NULL,created_at REAL NOT NULL,
            PRIMARY KEY(owner,event_id,version,kind));""")
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(notification_events)')}
        if 'registered_at' not in columns:
            self.db.execute('ALTER TABLE notification_events ADD COLUMN registered_at REAL')
        outbox_columns = {row[1] for row in self.db.execute('PRAGMA table_info(notification_outbox)')}
        if 'approval_id' not in outbox_columns:
            self.db.execute('ALTER TABLE notification_outbox ADD COLUMN approval_id TEXT')
        self.db.execute('CREATE TABLE IF NOT EXISTS briefing_clock (id INTEGER PRIMARY KEY CHECK(id=1), last_tick REAL NOT NULL)')
        self.db.commit()

    def register(self, owner: str, event_id: str, version: int, decision: str, *,
                 urgent: bool, expires_at: float, approval_status: str = "PENDING_APPROVAL", registered_at: float | None = None):
        with self.db:
            latest = self.db.execute("SELECT max(version) FROM notification_events WHERE owner=? AND event_id=?",
                                     (owner, event_id)).fetchone()[0]
            if latest is not None and version <= latest:
                return False
            self.db.execute("INSERT INTO notification_events(owner,event_id,version,decision,urgent,expires_at,approval_status,registered_at) VALUES(?,?,?,?,?,?,?,?)",
                             (owner,event_id,version,decision,int(urgent),expires_at,approval_status,registered_at))
            return True

    def _latest_eligible(self, now: float):
        return self.db.execute("""SELECT e.* FROM notification_events e JOIN
            (SELECT owner,event_id,max(version) version FROM notification_events GROUP BY owner,event_id) l
            USING(owner,event_id,version) WHERE e.decision='ACTION' AND e.expires_at>?""", (now,)).fetchall()

    def _approval(self, row):
        status = row["approval_status"]
        if self.approval_reader:
            status = self.approval_reader.status(row["owner"], row["event_id"], row["version"])
        return status

    def immediate(self, now: float) -> list[Notice]:
        return self._deliver(now, "instant", urgent=True)

    def briefing(self, now: float, *, slot: float | None = None) -> list[Notice]:
        return self._deliver(now, "digest", urgent=False, slot=slot)

    def _deliver(self, now: float, kind: str, *, urgent: bool, slot: float | None = None):
        created = []
        for row in self._latest_eligible(now):
            if (slot is not None and row['registered_at'] is not None and row['registered_at'] > slot) or bool(row["urgent"]) != urgent:
                continue
            # External approval is advisory. Local eligibility and insertion are
            # one statement. No external calls while holding a SQLite write lock.
            ref_reader = getattr(type(self.approval_reader), 'approval_id', None)
            ref_reader = ref_reader.__get__(self.approval_reader) if callable(ref_reader) else None
            if ref_reader:
                approval_id = ref_reader(row['owner'], row['event_id'], row['version'])
                if not approval_id or ref_reader(row['owner'], row['event_id'], row['version']) != approval_id:
                    continue
            else:
                approval_id = None
                if self._approval(row) != "PENDING_APPROVAL" or self._approval(row) != "PENDING_APPROVAL":
                    continue
            with self.db:
                if not self.db.in_transaction:
                    self.db.execute("BEGIN IMMEDIATE")
                at = self.clock() if self.clock else now
                cur = self.db.execute("""INSERT OR IGNORE INTO notification_outbox(owner,event_id,version,kind,created_at,approval_id)
                    SELECT e.owner,e.event_id,e.version,?,?,? FROM notification_events e
                    WHERE e.owner=? AND e.event_id=? AND e.version=? AND e.urgent=?
                    AND e.decision='ACTION' AND e.approval_status='PENDING_APPROVAL'
                    AND e.expires_at>? AND NOT EXISTS (
                        SELECT 1 FROM notification_events newer
                        WHERE newer.owner=e.owner AND newer.event_id=e.event_id
                        AND newer.version>e.version)""",
                    (kind, at, approval_id, row["owner"], row["event_id"], row["version"], int(urgent), at))
                if cur.rowcount:
                    created.append(Notice(row["owner"], row["event_id"], row["version"], kind))
        return created

    def close(self):
        self.db.close()

