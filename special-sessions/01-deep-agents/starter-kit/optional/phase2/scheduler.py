"""Restart-safe polling scheduler with a SQLite lease ledger.

The collector and processor are injected. An item is marked done only after
processing succeeds; expired leases are reclaimed after a process crash.
"""
from __future__ import annotations

import argparse
import json
import signal
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


@dataclass(frozen=True)
class ScheduleStats:
    fetched: int = 0
    processed: int = 0
    skipped: int = 0
    failed: int = 0


class Scheduler:
    def __init__(self, db_path: str | Path, collector: Callable[[], Iterable[Any]],
                 processor: Callable[[Any], Any], *, owner: str = "scheduler",
                 lease_seconds: int = 300, max_retries: int = 2,
                 clock: Callable[[], float] = time.time):
        if lease_seconds <= 0 or max_retries < 0:
            raise ValueError("lease_seconds must be positive and max_retries non-negative")
        self.db_path, self.collector, self.processor = str(db_path), collector, processor
        self.owner, self.lease_seconds, self.max_retries, self.clock = owner, lease_seconds, max_retries, clock
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with closing(self._connect()) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS scheduler_jobs(
                event_id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('pending','running','done','failed')),
                attempts INTEGER NOT NULL DEFAULT 0, lease_owner TEXT, lease_until REAL,
                error TEXT, updated_at REAL NOT NULL,
                PRIMARY KEY(event_id,version))""")

    @staticmethod
    def _identity(event: Any) -> tuple[str, int, dict]:
        if isinstance(event, dict):
            eid, version = event.get("event_id", event.get("key")), event.get("version")
            payload = event
        else:
            eid, version = getattr(event, "event_id", getattr(event, "key", None)), getattr(event, "version", None)
            payload = vars(event) if hasattr(event, "__dict__") else {"event_id": eid, "version": version}
        if not eid or not isinstance(version, int) or version < 1:
            raise ValueError("event requires stable event_id/key and positive integer version")
        return str(eid), version, payload

    def _ingest(self, batch=None) -> int:
        batch = list(self.collector() if batch is None else batch)
        now = self.clock()
        with closing(self._connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            for item in batch:
                eid, version, payload = self._identity(item)
                c.execute("""INSERT OR IGNORE INTO scheduler_jobs(event_id,version,payload,state,updated_at)
                             VALUES(?,?,?,'pending',?)""", (eid, version, json.dumps(payload, default=str), now))
            c.commit()
        return len(batch)

    def _renew(self, event_id, version, token):
        with closing(self._connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            now = self.clock()
            result = c.execute("""UPDATE scheduler_jobs SET lease_until=?
                WHERE event_id=? AND version=? AND state='running'
                AND lease_owner=? AND lease_until>?""",
                (now + self.lease_seconds, event_id, version, token, now))
            c.commit()
            return result.rowcount == 1

    def _process(self, row, token, payload):
        stop = threading.Event()

        def heartbeat():
            while not stop.wait(self.lease_seconds / 3):
                try:
                    if not self._renew(row["event_id"], row["version"], token):
                        return
                except sqlite3.Error:
                    # Completion still requires a live token. Never revive a lost claim.
                    return

        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            self.processor(payload)
        finally:
            stop.set()
            thread.join()

    def receive_event(self, event) -> ScheduleStats:
        """Immediately ingest an event without calling the polling collector."""
        return self._run_once([event])

    def run_once(self) -> ScheduleStats:
        return self._run_once(None)

    def _run_once(self, batch) -> ScheduleStats:
        try:
            fetched = self._ingest(batch)
        except Exception:
            return ScheduleStats(failed=1)
        processed = skipped = failed = 0
        # Reclaim only work already expired when this tick started.
        recovery_cutoff = self.clock()
        while True:
            with closing(self._connect()) as c:
                c.execute("BEGIN IMMEDIATE")
                now = self.clock()
                row = c.execute("""SELECT * FROM scheduler_jobs
                    WHERE state='pending' OR (state='running' AND lease_until<=?)
                    ORDER BY updated_at,event_id,version LIMIT 1""", (min(now, recovery_cutoff),)).fetchone()
                if row is None:
                    break
                if row["attempts"] >= self.max_retries + 1:
                    c.execute("UPDATE scheduler_jobs SET state='failed',error='retry limit exceeded',updated_at=? WHERE event_id=? AND version=?",
                              (now, row["event_id"], row["version"]))
                    c.commit()
                    failed += 1
                    continue
                claim_owner = f"{self.owner}:{uuid.uuid4().hex}"
                cur = c.execute("""UPDATE scheduler_jobs SET state='running',attempts=attempts+1,
                    lease_owner=?,lease_until=?,updated_at=? WHERE event_id=? AND version=?
                    AND (state='pending' OR (state='running' AND lease_until<=?))""",
                    (claim_owner, now + self.lease_seconds, now, row["event_id"], row["version"], now))
                if cur.rowcount != 1:
                    skipped += 1
                    continue
                c.commit()
                payload = json.loads(row["payload"])
            try:
                self._process(row, claim_owner, payload)
            except Exception as exc:
                with closing(self._connect()) as c:
                    c.execute("BEGIN IMMEDIATE")
                    finished = self.clock()
                    updated = c.execute("UPDATE scheduler_jobs SET state='pending',lease_owner=NULL,lease_until=NULL,error=?,updated_at=? WHERE event_id=? AND version=? AND lease_owner=? AND lease_until>?",
                                        (type(exc).__name__, finished, row["event_id"], row["version"], claim_owner, finished))
                    c.commit()
                if updated.rowcount:
                    failed += 1
                else:
                    skipped += 1
                break  # retries occur on the next scheduler tick, never in a hot loop
            else:
                with closing(self._connect()) as c:
                    c.execute("BEGIN IMMEDIATE")
                    finished = self.clock()
                    updated = c.execute("UPDATE scheduler_jobs SET state='done',lease_owner=NULL,lease_until=NULL,error=NULL,updated_at=? WHERE event_id=? AND version=? AND lease_owner=? AND lease_until>?",
                                        (finished, row["event_id"], row["version"], claim_owner, finished))
                    c.commit()
                if updated.rowcount:
                    processed += 1
                else:
                    skipped += 1
        return ScheduleStats(fetched, processed, skipped, failed)

    def run(self, *, interval: float = 60, max_iterations: int | None = None,
            stop_event: threading.Event | None = None, on_iteration: Callable[[ScheduleStats], None] | None = None):
        if interval <= 0 or (max_iterations is not None and max_iterations < 1):
            raise ValueError("interval and max_iterations must be positive")
        stop = stop_event or threading.Event()
        count = 0
        while not stop.is_set() and (max_iterations is None or count < max_iterations):
            stats = self.run_once()
            if on_iteration:
                on_iteration(stats)
            count += 1
            if max_iterations is None or count < max_iterations:
                stop.wait(interval)
        return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="phase2-scheduler.sqlite3")
    parser.add_argument("--interval", type=float, default=60)
    parser.add_argument("--iterations", type=int, default=1, help="0 means run until Ctrl+C")
    args = parser.parse_args(argv)
    # CLI is safe offline; applications replace these injected adapters.
    scheduler = Scheduler(args.db, lambda: (), lambda event: None)
    stop = threading.Event()
    old = signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        scheduler.run(interval=args.interval, max_iterations=None if args.iterations == 0 else args.iterations,
                      stop_event=stop, on_iteration=lambda stats: print(stats))
    finally:
        signal.signal(signal.SIGINT, old)


if __name__ == "__main__":
    main()

