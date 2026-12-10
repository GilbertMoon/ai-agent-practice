"""Public scope / secret scan (plan §15)."""
import subprocess
import sys

from axpaths import ROOT


def test_public_scope_scan_passes():
    r = subprocess.run([sys.executable, "architecture/scripts/check_public_scope.py"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


def test_scanner_detects_planted_secrets():
    import check_public_scope as c
    planted = {
        "key": "OPENAI_API_KEY=sk-" + "A" * 40,
        "jwt": "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxIn0." + "x" * 20,
        "pg": "postgres" + "ql://" + "placeholder-host/db",  # scheme alone triggers the rule; no credential form
        "path": "C:" + "\\Users\\someone\\project",
        "email": "someone" + "@gmail.com",
    }
    for name, text in planted.items():
        findings = []
        c.scan_text(name, text, findings)
        assert findings, f"scanner missed planted {name}"


def test_scanner_allows_noreply_coauthor():
    import check_public_scope as c
    findings = []
    c.scan_text("log", "Co-Authored-By: Bot <noreply" + "@anthropic.com>", findings, check_urls=False)
    assert findings == []


def test_extra_private_patterns_file(tmp_path):
    import json
    pat = tmp_path / "private.txt"
    pat.write_text("# private names are kept outside the repo\nsecret-folder-name\n", encoding="utf-8")
    probe = tmp_path / "probe"
    r = subprocess.run([sys.executable, "architecture/scripts/check_public_scope.py", "--extra-patterns", str(pat)], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    assert json.loads(r.stdout)["status"] == "PASS", r.stdout   # repo is clean against the extra pattern too
    import check_public_scope as c
    c.PATTERNS["probe"] = "secret-folder-name"
    try:
        f = []
        c.scan_text("x", "see secret-folder-name/a.py", f)
        assert f and f[0]["rule"] == "probe"
    finally:
        del c.PATTERNS["probe"]
