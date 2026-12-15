"""Explicit, opt-in bridges to Phase 1. Importing this module does not start a service."""
from __future__ import annotations

import threading
from dataclasses import dataclass


class CollectorRunner:
    """Phase 1 owns persistence and dispatch; this runner only controls polling."""
    def __init__(self, collector):
        self.collector = collector

    @classmethod
    def fixture(cls, user, snapshot=1, *, build=None):
        if build is None:
            from app.feeds.collector import build_collector
            build = build_collector
        collector, _ = build("fixture", snapshot=snapshot, dispatch_user=user)
        return cls(collector)

    def run(self, interval=60, iterations=1, stop=None):
        if interval <= 0 or (iterations is not None and iterations < 1):
            raise ValueError("interval and iterations must be positive")
        stop = stop or threading.Event()
        results = []
        while not stop.is_set() and (iterations is None or len(results) < iterations):
            results.append(self.collector.collect_once())
            if iterations is None or len(results) < iterations:
                stop.wait(interval)
        return results


class ApprovalValidity:
    def __init__(self, validity=None):
        if validity is None:
            from app.approvals import validity
        self.validity = validity

    def check(self, owner, approval_id):
        if not owner or not approval_id:
            raise ValueError("owner and approval_id required")
        return self.validity(approval_id, owner)


@dataclass(frozen=True)
class Briefing:
    owner: str
    items: tuple
    text: str


def group_briefings(notices):
    """Render one local preview per owner; no transport or approval action."""
    grouped = {}
    for notice in notices:
        grouped.setdefault(notice.owner, []).append(notice)
    return [Briefing(owner, tuple(items), "\n".join(
        f"{item.event_id} v{item.version}" for item in items))
        for owner, items in sorted(grouped.items()) if items]
