"""Chapter 04 public scope: deployable, no private paths or secrets, NOT_PUBLIC Reference never located or linked,
and the page states it is synthetic and pre-computed."""
import hashlib
import json
import re
import subprocess
import sys

from axpaths import ARCH, ROOT, load


# 비공개 평가 질문은 문구 대신 SHA-256과 길이로만 대조한다(테스트 파일에 문구를 남기지 않는다).
BLOCKED_QUESTION_SHA256 = "a69557e9c139f50246f6909ead209e09e8d3a2209d2b72530b8258a2c0098b57"
BLOCKED_QUESTION_LEN = 15


def contains_blocked_question(text):
    n = BLOCKED_QUESTION_LEN
    return any(hashlib.sha256(text[i:i + n].encode("utf-8")).hexdigest() == BLOCKED_QUESTION_SHA256
               for i in range(len(text) - n + 1))


CH = ARCH / "chapter04"
PUBLIC = [CH / "index.html", CH / "standalone.html", CH / "figures" / "building_blocks.svg", *sorted(CH.glob("public_*.json"))]


def test_chapter04_files_are_deployable_and_scanned():
    r = subprocess.run([sys.executable, "architecture/scripts/check_public_scope.py"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8")
    out = json.loads(r.stdout)
    assert out["status"] == "PASS", out["findings"]
    rel = {p.relative_to(ARCH).as_posix() for p in PUBLIC}
    assert rel <= set(out["deploy_files"])


def test_no_private_paths_secrets_or_private_markers():
    for p in PUBLIC:
        t = p.read_text(encoding="utf-8")
        assert not re.search(r"practice/advanced-rag|reference-implementations|/reports/|\.env\b|C:\\\\|/Users/", t), p.name
        assert not re.search(r"sk-[A-Za-z0-9]{16,}|postgres(ql)?://|\.supabase\.co\b|pooler\.", t), p.name
        assert not contains_blocked_question(t), p.name


def test_reference_is_not_public_and_public_code_is_pending_only():
    fm = load(CH / "public_function_map.json")
    prefix = "https://github.com/GilbertMoon/ai-agent-practice/blob/"
    for s in fm["symbols"]:
        src = s["source"]
        if src["status"] == "PUBLIC_VERIFIED":                    # only public lab code, pinned to a commit SHA
            assert src["path"].startswith(("book/lessons/advanced-rag/chapter04/",
                                           "completed-examples/advanced-rag/chapter04/ch04_deep_agents/"))
            assert (ROOT / src["path"]).is_file()
            assert re.fullmatch(re.escape(prefix) + r"[0-9a-f]{40}/" + re.escape(src["path"]) + r"#L\d+-L\d+", src["url"])
        else:
            assert "path" not in src and "url" not in src
    np = [s for s in fm["symbols"] if s["source"]["status"] == "NOT_PUBLIC"]
    assert np and all(s["chapter_role"] == "PREVIOUS_HANDOFF" for s in np)


def test_csp_and_static_notice():
    html = (CH / "index.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in html and "connect-src 'self'" in html and "<script src=\"../shared/explorer.js\">" in html
    flow = load(CH / "public_execution_flow.json")
    assert flow["modes"] == ["FIXTURE"]
    assert all(sum(s["external_calls"].values()) == 0 for s in flow["scenarios"])
    assert not any(e["kind"] in ("EXTERNAL_REQUEST", "DB_CONNECT", "DB_QUERY", "HTTP_REQUEST") for e in flow["edges"])
    notes = load(CH / "public_release.json")["notes"]
    assert "어떤 요청도 보내지 않는다" in notes and "미리 실행" in notes
