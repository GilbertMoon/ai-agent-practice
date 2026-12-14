"""Offline preview adapter: server decisions and approval checks to mock notices.

Approval lookup is advisory and cannot be atomic with the SQLite outbox.
Production delivery must revalidate in the Phase 1 transaction.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from service_adapters import group_briefings


class ApprovalReader:
    """Resolve an owner/event/version to an approval and validate it read-only."""
    def __init__(self, lookup, validity):
        self.lookup, self.validity = lookup, validity

    def status(self, owner, event_id, version):
        return 'PENDING_APPROVAL' if self.approval_id(owner, event_id, version) else 'INVALID'

    def approval_id(self, owner, event_id, version):
        try:
            approval = self.lookup(owner, event_id, version)
            if not approval or (approval['user_id'], approval['event_id'], approval['event_version']) != (owner, event_id, version):
                return None
            result = self.validity.check(owner, approval['approval_id'])
            return approval['approval_id'] if result.get('ok') is True and result.get('status') == 'PENDING_APPROVAL' and approval['approval_id'] else None
        except Exception:
            return None


class NotificationService:
    def __init__(self, policy, approval_reader, slots=(time(9), time(13), time(18))):
        if not slots: raise ValueError('at least one briefing slot is required')
        self.policy, self.slots = policy, tuple(sorted(slots))
        self.policy.approval_reader = approval_reader

    def register(self, owner, event_id, version, decision, *, urgent, expires_at, registered_at=None):
        """Accept only trusted server-validated event identities, never client input."""
        if registered_at is None:
            row = self.policy.db.execute('SELECT last_tick FROM briefing_clock WHERE id=1').fetchone()
            registered_at = row[0] if row else None
        if decision.final_decision != 'ACTION' or not decision.requires_approval:
            self.policy.register(owner,event_id,version,decision.final_decision,urgent=urgent,expires_at=expires_at,
                                 approval_status='INVALID', registered_at=registered_at)
            return False
        # Persist the latest server event even when approval lookup is temporarily
        # unavailable. The outbox policy checks approval again at delivery.
        eligible = self.policy.approval_reader.status(owner, event_id, version) == 'PENDING_APPROVAL'
        inserted = self.policy.register(owner,event_id,version,'ACTION',urgent=urgent,expires_at=expires_at,registered_at=registered_at)
        return inserted and eligible

    def tick(self, timestamp):
        """Catch up only the latest slot; first tick catches up only at a slot."""
        instant=self.policy.immediate(timestamp)
        local=datetime.fromtimestamp(timestamp,ZoneInfo('Asia/Seoul'))
        candidates = [datetime.combine(local.date() - timedelta(days=days), slot, tzinfo=local.tzinfo).timestamp()
                      for days in (0,1) for slot in self.slots]
        slot = max(t for t in candidates if t <= timestamp)
        row = self.policy.db.execute('SELECT last_tick FROM briefing_clock WHERE id=1').fetchone()
        last = row[0] if row else None
        due = (last is not None and last < slot <= timestamp) or (last is None and timestamp == slot) or (last == slot == timestamp)
        if not due and last is not None and last >= slot:
            # Retry pending events that were already present by the scheduled slot;
            # later registrations must wait for the next slot.
            due = bool(self.policy.db.execute("""SELECT 1 FROM notification_events e
                WHERE e.decision='ACTION' AND e.urgent=0 AND e.expires_at>?
                AND (e.registered_at IS NULL OR e.registered_at<=?)
                AND NOT EXISTS (SELECT 1 FROM notification_events newer WHERE newer.owner=e.owner AND newer.event_id=e.event_id AND newer.version>e.version)
                AND NOT EXISTS (SELECT 1 FROM notification_outbox o WHERE o.owner=e.owner AND o.event_id=e.event_id AND o.version=e.version AND o.kind='digest') LIMIT 1""", (timestamp, slot)).fetchone())
        groups = group_briefings(self.policy.briefing(timestamp, slot=slot)) if due else []
        with self.policy.db:
            self.policy.db.execute('INSERT INTO briefing_clock VALUES(1,?) ON CONFLICT(id) DO UPDATE SET last_tick=excluded.last_tick', (timestamp,))
        return instant, groups
