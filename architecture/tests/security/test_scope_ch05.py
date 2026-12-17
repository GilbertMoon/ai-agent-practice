"""Chapter 05 public scope: deployable files only, no private paths or secrets, public pinned sources, static page."""
import hashlib
import json
import re
import subprocess
import sys

from axpaths import ARCH, ROOT, load

# 비공개 평가 질문은 문구 대신 SHA-256과 길이로만 대조한다(테스트 파일에 문구를 남기지 않는다).
BLOCKED_QUESTION_SHA256 = "a69557e9c139f50246f6909ead209e09e8d3a2209d2b72530b8258a2c0098b57"
BLOCKED_QUESTION_LEN = 15

CH = ARCH / "chapter05"
PUBLIC = [CH / "index.html", CH / "standalone.html", CH / "figures" / "building_blocks.svg", *sorted(CH.glob("public_*.json"))]


def contains_blocked_question(text):
    n = BLOCKED_QUESTION_LEN
    return any(hashlib.sha256(text[i:i + n].encode("utf-8")).hexdigest() == BLOCKED_QUESTION_SHA256
               for i in range(len(text) - n + 1))


def test_chapter05_files_are_deployable_and_scanned():
    r = subprocess.run([sys.executable, "architecture/scripts/check_public_scope.py"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    out = json.loads(r.stdout)
    assert out["status"] == "PASS", out["findings"]
    assert {p.relative_to(ARCH).as_posix() for p in PUBLIC} <= set(out["deploy_files"])


def test_no_private_paths_secrets_or_private_markers():
    for p in PUBLIC:
        t = p.read_text(encoding="utf-8")
        assert not re.search(r"practice/advanced-rag|reference-implementations|/reports/|\.env\b|C:\\\\|/Users/", t), p.name
        assert not re.search(r"sk-[A-Za-z0-9]{16,}|postgres(ql)?://|\.supabase\.co\b|pooler\.", t), p.name
        assert not contains_blocked_question(t), p.name


def test_sources_are_public_and_pinned_to_one_commit():
    commit = load(CH / "public_release.json")["public_source"]["commit"]
    prefix = "https://github.com/GilbertMoon/ai-agent-practice/blob/" + commit + "/"
    for s in load(CH / "public_function_map.json")["symbols"]:
        src = s["source"]
        assert src["status"] == "PUBLIC_VERIFIED", s["symbol_id"]
        assert src["path"] in ("book/lessons/advanced-rag/chapter05/ch05_graph_lab.py",
                               "completed-examples/advanced-rag/chapter04/ch04_deep_agents/agent.py")
        assert src["url"] == f"{prefix}{src['path']}#L{src['start_line']}-L{src['end_line']}"


def test_csp_and_static_notice():
    html = (CH / "index.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in html and "connect-src 'self'" in html and "<script src=\"../shared/explorer.js\">" in html
    flow = load(CH / "public_execution_flow.json")
    assert flow["modes"] == ["FIXTURE"]
    assert all(sum(s["external_calls"].values()) == 0 for s in flow["scenarios"])
    assert not any(e["kind"] in ("EXTERNAL_REQUEST", "DB_CONNECT", "DB_QUERY", "HTTP_REQUEST") for e in flow["edges"])
    notes = load(CH / "public_release.json")["notes"]
    assert "어떤 요청도 보내지 않는다" in notes and "미리 실행" in notes
