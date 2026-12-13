"""합성 사용자 프로필·기존 안전관리 문서 적재(멱등). python -m app.seed"""
from __future__ import annotations

import json
import sys

from app import db
from app.config import DATA_DIR

PROFILE_FILE = DATA_DIR / "profiles" / "profiles.json"


def seed() -> dict:
    data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
    for p in data["profiles"]:
        db.execute("""INSERT INTO user_profiles (user_id, display_name, profile) VALUES (%s,%s,%s)
                      ON CONFLICT (user_id) DO UPDATE SET display_name=EXCLUDED.display_name, profile=EXCLUDED.profile,
                        updated_at=now()""", (p["user_id"], p["display_name"], db.json_param(p)))
    for a in data["assessments"]:
        db.execute("""INSERT INTO assessments (assessment_id, user_id, issue_key, title, status, body)
                      VALUES (%s,%s,%s,%s,%s,%s)
                      ON CONFLICT (assessment_id) DO UPDATE SET title=EXCLUDED.title, status=EXCLUDED.status,
                        body=EXCLUDED.body, updated_at=now()""",
                   (a["assessment_id"], a["user_id"], a["issue_key"], a["title"], a["status"], db.json_param(a["body"])))
    return {"profiles": len(data["profiles"]), "assessments": len(data["assessments"])}


if __name__ == "__main__":
    db.migrate()
    print(json.dumps(seed(), ensure_ascii=False))
    sys.exit(0)
