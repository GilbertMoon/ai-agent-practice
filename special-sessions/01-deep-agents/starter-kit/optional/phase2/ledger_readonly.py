"""Owner-scoped SQLite ledger reader for the optional offline exercise.

Times are integer minutes in the fixture's Asia/Seoul virtual calendar.
The caller is responsible for authenticating owner before calling this API.
"""
import sqlite3
from pathlib import Path
from ledger_query import IntentClassifier


class ReadOnlyLedger:
    def __init__(self, path):
        uri=Path(path).resolve().as_uri()+'?mode=ro'
        self.db=sqlite3.connect(uri,uri=True)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA query_only=ON')
        self.classifier=IntentClassifier()

    def close(self): self.db.close()

    def ask(self, owner, question, now):
        if not owner: raise PermissionError('authenticated owner required')
        intent=self.classifier.classify(question)
        fields='l.id,l.version,l.received,l.source,l.decision,l.reason,l.evidence_id'
        latest='NOT EXISTS (SELECT 1 FROM ledger n WHERE n.owner=l.owner AND n.id=l.id AND n.version>l.version)'
        args=[owner]; where='l.owner=?'
        if intent.kind=='history':
            where+=' AND l.id=?'; args.append(intent.event_id)
        elif intent.kind=='evidence':
            where+=f' AND {latest} AND l.id=?'; args.append(intent.event_id)
        elif intent.kind=='new':
            day=now//1440*1440
            where+=f' AND {latest} AND (SELECT min(h.received) FROM ledger h WHERE h.owner=l.owner AND h.id=l.id) BETWEEN ? AND ?'
            args.extend([day,now])
        elif intent.kind=='changed':
            day=now//1440*1440
            fields+=", (SELECT h.version FROM ledger h WHERE h.owner=l.owner AND h.id=l.id AND h.version<l.version ORDER BY h.version DESC LIMIT 1) AS previous_version, (SELECT h.decision FROM ledger h WHERE h.owner=l.owner AND h.id=l.id AND h.version<l.version ORDER BY h.version DESC LIMIT 1) AS previous_decision, (SELECT h.evidence_id FROM ledger h WHERE h.owner=l.owner AND h.id=l.id AND h.version<l.version ORDER BY h.version DESC LIMIT 1) AS previous_evidence_id"
            where+=f' AND {latest} AND l.received BETWEEN ? AND ? AND EXISTS (SELECT 1 FROM ledger h WHERE h.owner=l.owner AND h.id=l.id AND h.version<l.version AND h.received<?)'
            args.extend([day,now,day])
        elif intent.kind=='pending':
            where+=f" AND {latest} AND l.decision='ACTION' AND l.expires>? AND EXISTS (SELECT 1 FROM approvals a WHERE a.owner=l.owner AND a.event_id=l.id AND a.version=l.version AND a.status='PENDING_APPROVAL' AND a.expires>?)"
            args.extend([now,now])
        else: raise ValueError('unsupported query')
        sql=f'SELECT {fields}, CASE WHEN {latest} THEN 1 ELSE 0 END AS is_latest FROM ledger l WHERE {where} ORDER BY l.id,l.version'
        return [dict(row) for row in self.db.execute(sql,args)]
