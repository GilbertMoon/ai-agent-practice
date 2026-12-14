"""Approval-aware, idempotent notification policy backed by a mock outbox."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class ApprovalReader(Protocol):
    def status(self, owner: str, event_id: str, version: int) -> str: ...


@dataclass(frozen=True)
class Notice:
    owner: str
    event_id: str
    version: int
    kind: str


class NotificationPolicy:
    def __init__(self, path: str | Path, approval_reader: ApprovalReader | None = None):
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

    def register(self, owner: str, event_id: str, version: int, decision: str, *,
                 urgent: bool, expires_at: float, approval_status: str = "PENDING_APPROVAL"):
        with self.db:
            latest = self.db.execute("SELECT max(version) FROM notification_events WHERE owner=? AND event_id=?",
                                     (owner, event_id)).fetchone()[0]
            if latest is not None and version <= latest:
                return False
            self.db.execute("INSERT INTO notification_events VALUES(?,?,?,?,?,?,?)",
                             (owner,event_id,version,decision,int(urgent),expires_at,approval_status))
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

    def briefing(self, now: float) -> list[Notice]:
        return self._deliver(now, "digest", urgent=False)

    def _deliver(self, now: float, kind: str, *, urgent: bool):
        created = []
        with self.db:
            for row in self._latest_eligible(now):
                if bool(row["urgent"]) != urgent or self._approval(row) != "PENDING_APPROVAL":
                    continue
                # Re-read eligibility immediately before recording delivery: a
                # correction or approval decision may have landed since the batch read.
                latest = self.db.execute("""SELECT * FROM notification_events
                    WHERE owner=? AND event_id=? ORDER BY version DESC LIMIT 1""",
                    (row["owner"], row["event_id"])).fetchone()
                if (latest is None or latest["version"] != row["version"] or
                    latest["decision"] != "ACTION" or latest["expires_at"] <= now or
                    bool(latest["urgent"]) != urgent or self._approval(latest) != "PENDING_APPROVAL"):
                    continue
                cur = self.db.execute("INSERT OR IGNORE INTO notification_outbox VALUES(?,?,?,?,?)",
                                      (row["owner"],row["event_id"],row["version"],kind,now))
                if cur.rowcount:
                    created.append(Notice(row["owner"],row["event_id"],row["version"],kind))
        return created

    def close(self):
        self.db.close()
