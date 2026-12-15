"""SafetyMate optional offline lab. Clock values are minutes since day 0."""
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Event:
    key: str
    version: int
    source: str
    mode: str = "normal"
    urgent: bool = False
    expires: int = 1440


def mock_model(event, tier):
    # Synthetic values for arithmetic practice only, not provider benchmarks.
    tokens, ms, units = (100, 50, 1) if tier == "small" else (200, 120, 6)
    flag = event.mode
    if tier == "large" and flag == "conflict":
        flag = "normal"
    return dict(tier=tier, tokens=tokens, ms=ms, units=units, result=flag)


def route(event, model=mock_model):
    if not event.source:
        return "HOLD", "no evidence", []
    trace = [model(event, "small")]
    reason = trace[0]["result"]
    if reason in ("conflict", "invalid"):
        trace.append(model(event, "large"))
    status = {"normal": "ACTION", "silent": "SILENT"}.get(trace[-1]["result"], "HOLD")
    return status, reason, trace


class Lab:
    def __init__(self, path, user):
        self.user = user  # trusted session, never extracted from the question
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS ledger(
            owner TEXT, id TEXT, version INTEGER, received INTEGER, source TEXT,
            decision TEXT, reason TEXT, trace TEXT, urgent INTEGER, expires INTEGER,
            notice TEXT, PRIMARY KEY(owner,id,version))""")
        self.db.execute("""CREATE VIEW IF NOT EXISTS latest AS SELECT * FROM ledger a
            WHERE NOT EXISTS (SELECT 1 FROM ledger b WHERE a.owner=b.owner
            AND a.id=b.id AND b.version>a.version)""")

    def receive(self, event, now, model=mock_model):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT version FROM latest WHERE owner=? AND id=?",
                                  (self.user, event.key)).fetchone()
            if row and row[0] >= event.version:
                return []
            status, reason, trace = route(event, model)
            notice = "instant" if status == "ACTION" and event.urgent and now < event.expires else None
            self.db.execute("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (self.user, event.key, event.version, now, event.source,
                             status, reason, json.dumps(trace), event.urgent, event.expires, notice))
            return trace

    def tick(self, now, fetch, model=mock_model):
        # A poll returns a snapshot, so failed items can be retried on the next tick.
        for attempt in range(2):
            try:
                batch = list(fetch())
                break
            except TimeoutError:
                if attempt:
                    raise
        calls = []
        for event in batch:
            calls.extend(self.receive(event, now, model))
        return calls

    def digest(self, now):
        # The notice column is a mock outbox. No approval or external delivery.
        with self.db:
            rows = self.db.execute("""UPDATE ledger SET notice='digest'
                WHERE owner=? AND notice IS NULL AND decision='ACTION'
                AND urgent=0 AND received<=? AND expires>?
                AND (owner,id,version) IN (SELECT owner,id,version FROM latest)
                RETURNING id,version""", (self.user, now, now)).fetchall()
            return sorted((r[0], r[1]) for r in rows)

    def ask(self, question, now):
        # Constrained Korean intent matching. No generated SQL.
        sql = "SELECT id,version,source,decision,reason FROM latest WHERE owner=?"
        args = [self.user]
        if question == "오늘 새로 들어온 사건은?":
            sql += """ AND id IN (SELECT id FROM ledger WHERE owner=?
                      GROUP BY id HAVING min(received) BETWEEN ? AND ?)"""
            args.extend([self.user, now // 1440 * 1440, now])
        elif question == "어제 대비 변경된 사건은?":
            sql += """ AND received BETWEEN ? AND ? AND EXISTS
                (SELECT 1 FROM ledger h WHERE h.owner=latest.owner AND h.id=latest.id
                 AND h.received<?)"""
            day = now // 1440 * 1440
            args.extend([day, now, day])
        elif question == "검토 대기 목록은?":
            sql += " AND decision='ACTION' AND expires>?"
            args.append(now)
        elif question.endswith(" 판단 이유는?"):
            sql += " AND id=?"
            args.append(question.split()[0])
        else:
            raise ValueError("지원하지 않는 질문입니다.")
        return [dict(r) for r in self.db.execute(sql + " ORDER BY id", args)]


def demo(path):
    lab = Lab(path, "demo")
    batch = [Event("A", 1, "D1 p.2", "conflict", True),
             Event("B", 1, "D2 p.4"), Event("C", 1, "D3 p.7", "invalid"),
             Event("D", 1, "")]
    for minute in (0, 5, 10):
        calls = lab.tick(minute, lambda: batch)
        print(minute, "calls", len(calls),
              {k: sum(c[k] for c in calls) for k in ("tokens", "ms", "units")})
        if minute == 5:
            lab.receive(Event("B", 2, "D2 p.5"), 6)
    print("instant", lab.db.execute("SELECT id FROM latest WHERE notice='instant'").fetchone()[0])
    print("digest", lab.digest(15), "repeat", lab.digest(15))
    print(lab.ask("오늘 새로 들어온 사건은?", 15))
    lab.db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        demo(Path(folder) / "demo.db")
