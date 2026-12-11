"""Chapter 03 public scope: deploy allowlist covers chapter03, private details stay out of the public data.

Only generic markers are tested here; private names are checked outside the repository
(check_public_scope.py --extra-patterns)."""
import json
import re
import subprocess
import sys

from axpaths import ARCH, ROOT

CH = ARCH / "chapter03"
PUBLIC = [CH / "index.html", CH / "standalone.html", CH / "figures" / "building_blocks.svg", *sorted(CH.glob("public_*.json"))]


def test_chapter03_files_are_deployable_and_scanned():
    r = subprocess.run([sys.executable, "architecture/scripts/check_public_scope.py"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    out = json.loads(r.stdout)
    assert out["status"] == "PASS", out["findings"]
    rel = {p.relative_to(ARCH).as_posix() for p in PUBLIC}
    assert rel <= set(out["deploy_files"])


def test_no_private_paths_secrets_or_document_text_markers():
    for p in PUBLIC:
        t = p.read_text(encoding="utf-8")
        assert not re.search(r"practice/advanced-rag|/reports/|\.env\b|evaluation/|C:\\\\|/Users/", t), p.name
        assert not re.search(r"sk-[A-Za-z0-9]{16,}|postgres(ql)?://|\.supabase\.co\b|pooler\.", t), p.name
        assert "approval_id\": \"" not in t


def test_sql_objects_use_the_schema_placeholder():
    t = "\n".join(p.read_text(encoding="utf-8") for p in CH.glob("public_*.json"))
    for fn in ("match_v2", "register_v2", "store_v2", "activate_v2", "consistency_v2"):
        for m in re.finditer(r"([A-Za-z0-9_<>]+)\." + fn + r"\(", t):
            assert m.group(1) in ("<schema>", "repo"), m.group(0)   # SQL objects, or the Python repository object
