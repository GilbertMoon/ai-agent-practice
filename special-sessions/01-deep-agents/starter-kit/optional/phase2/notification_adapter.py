"""Offline preview adapter: server decisions and approval checks to mock notices.

Approval lookup is advisory and cannot be atomic with the SQLite outbox.
Production delivery must revalidate in the Phase 1 transaction.
"""
from datetime import datetime, time
from zoneinfo import ZoneInfo
from service_adapters import group_briefings


class ApprovalReader:
    """Resolve an owner/event/version to an approval and validate it read-only."""
    def __init__(self, lookup, validity):
        self.lookup, self.validity = lookup, validity

    def status(self, owner, event_id, version):
        try:
            approval = self.lookup(owner, event_id, version)
            if not approval or (approval['user_id'], approval['event_id'], approval['event_version']) != (owner, event_id, version):
                return 'INVALID'
            result = self.validity.check(owner, approval['approval_id'])
            return 'PENDING_APPROVAL' if result.get('ok') is True and result.get('status') == 'PENDING_APPROVAL' else 'INVALID'
        except Exception:
            return 'INVALID'


class NotificationService:
    def __init__(self, policy, approval_reader, slots=(time(9), time(13), time(18))):
        if not slots: raise ValueError('at least one briefing slot is required')
        self.policy, self.slots = policy, tuple(sorted(slots))
        self.policy.approval_reader = approval_reader

    def register(self, owner, event_id, version, decision, *, urgent, expires_at):
        if decision.final_decision != 'ACTION' or not decision.requires_approval:
            self.policy.register(owner,event_id,version,decision.final_decision,urgent=urgent,expires_at=expires_at,
                                 approval_status='INVALID')
            return False
        if self.policy.approval_reader.status(owner, event_id, version) != 'PENDING_APPROVAL':
            return False
        return self.policy.register(owner,event_id,version,'ACTION',urgent=urgent,expires_at=expires_at)

    def tick(self, timestamp):
        """Return immediate previews and grouped briefing previews at exact slot minutes."""
        instant=self.policy.immediate(timestamp)
        local=datetime.fromtimestamp(timestamp,ZoneInfo('Asia/Seoul'))
        due=any((local.hour, local.minute)==(slot.hour,slot.minute) for slot in self.slots)
        return instant, group_briefings(self.policy.briefing(timestamp)) if due else []
