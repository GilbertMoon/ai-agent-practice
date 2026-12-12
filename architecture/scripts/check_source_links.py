"""Verify every source link in the public function map (plan §4.4).

PUBLIC_VERIFIED links must point at a 40-hex public commit; the file must exist at that commit (git) and the
symbol must be defined inside the recorded line range (AST for Python, declaration search for JSX).
NOT_PUBLIC / LIBRARY / EXTERNAL entries must not carry a source URL. With --online every URL (source and
official docs) is fetched and must return HTTP 200.

PUBLIC_PENDING entries name a public file whose commit is not pinned yet: they carry no URL. When the file
exists in the working tree and a line range is recorded, the same definition check runs against the working
tree (a wrong range is an error). A missing file or a missing range is reported under "pending", not as an
error, so a chapter can be published before every public file lands; pin_source_links.py fills the ranges
and later turns PENDING into PUBLIC_VERIFIED links once the public commit exists.

usage: python architecture/scripts/check_source_links.py [--chapter-dir DIR] [--online]
       (default: every PUBLISHED chapter in chapters.json)
"""
import argparse
import ast
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ARCH = Path(__file__).resolve().parents[1]
ROOT = ARCH.parent
URL_RE = re.compile(r"^https://github\.com/GilbertMoon/ai-agent-practice/blob/([0-9a-f]{40})/(.+)#L(\d+)-L(\d+)$")


def git_show(commit, path):
    r = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def defined_in_range(text, path, name, start, end):
    """Definitions are checked by AST (identifier = name up to the first '(' or space); statement and
    decision symbols carry an exact code anchor as their name, which must appear verbatim in the range."""
    anchor, name = name, name.split("(")[0].split(" ")[0]
    lines = text.splitlines()
    if end > len(lines):
        return False, f"end_line {end} beyond file length {len(lines)}"
    if path.endswith(".py"):
        tree = ast.parse(text)
        for node in ast.walk(tree):
            n = getattr(node, "name", None)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n == name:
                if start <= node.lineno <= end:
                    return True, "ast"
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
                if start <= node.lineno <= end:
                    return True, "ast-assign"
        snippet = "\n".join(lines[start - 1:end])
        return (anchor in snippet), "text"  # decision/statement ranges inside a function
    snippet = "\n".join(lines[start - 1:end])
    # JSX/JS: require a declaration-shaped match, not a bare substring ("ask" must not match "task")
    if "#" in anchor:  # element symbols: tag#id
        tag, el_id = anchor.split(" ")[0].split("#", 1)
        return bool(re.search(rf'<{re.escape(tag)}\b[^>]*\bid="{re.escape(el_id)}"', snippet)), "jsx-element"
    ident = re.escape(name)
    decl = (rf"\bfunction\s+{ident}\b|\b(?:const|let|var)\s+{ident}\b|\[\s*\w+\s*,\s*{ident}\s*\]"
            rf"|\b{ident}\s*\(")
    return bool(re.search(decl, snippet)), "jsx-decl"


def fetch_ok(url):
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "architecture-explorer-link-check"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200, r.status
    except Exception as exc:  # noqa: BLE001
        return False, type(exc).__name__ + ":" + str(getattr(exc, "code", ""))


def check_dir(cdir, online_mode=False):
    fm = json.loads((Path(cdir) / "public_function_map.json").read_text(encoding="utf-8"))
    rel = json.loads((Path(cdir) / "public_release.json").read_text(encoding="utf-8"))
    errors, checked, online, pending, pending_ok = [], 0, [], [], 0
    commit = (rel.get("public_source") or {}).get("commit")
    for s in fm["symbols"]:
        src = s["source"]
        if src["status"] == "PUBLIC_PENDING":
            if src.get("url"):
                errors.append(f"{s['symbol_id']}: PUBLIC_PENDING must not have a source url")
                continue
            f = ROOT / src["path"]
            if not f.is_file():
                pending.append({"symbol_id": s["symbol_id"], "path": src["path"], "reason": "file not in working tree yet"})
                continue
            if "start_line" not in src:
                pending.append({"symbol_id": s["symbol_id"], "path": src["path"], "reason": "line range not recorded yet"})
                continue
            ok, how = defined_in_range(f.read_text(encoding="utf-8"), src["path"], s["name"], src["start_line"], src["end_line"])
            if not ok:
                errors.append(f"{s['symbol_id']}: '{s['name']}' not found in {src['path']}#L{src['start_line']}-L{src['end_line']}"
                              f" (working tree, {how})")
            else:
                pending_ok += 1
            continue
        if src["status"] != "PUBLIC_VERIFIED":
            if src.get("url"):
                errors.append(f"{s['symbol_id']}: {src['status']} must not have a source url")
            continue
        m = URL_RE.match(src["url"])
        if not m:
            errors.append(f"{s['symbol_id']}: url format")
            continue
        sha, path, start, end = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
        if sha != commit:
            errors.append(f"{s['symbol_id']}: link commit differs from public_release.public_source.commit")
        if path != src["path"] or start != src["start_line"] or end != src["end_line"]:
            errors.append(f"{s['symbol_id']}: url does not match path/line fields")
        text = git_show(sha, path)
        if text is None:
            errors.append(f"{s['symbol_id']}: {path} not found at public commit")
            continue
        ok, how = defined_in_range(text, path, s["name"], start, end)
        if not ok:
            errors.append(f"{s['symbol_id']}: '{s['name']}' not found in {path}#L{start}-L{end} ({how})")
        checked += 1
    if online_mode:
        urls = sorted({u for s in fm["symbols"] for u in (s["source"].get("url"), s["source"].get("doc_url")) if u})
        for u in urls:
            ok, status = fetch_ok(u)
            online.append({"url": u, "ok": ok, "status": status})
            if not ok:
                errors.append(f"online check failed: {u} ({status})")
    out = {"status": "PASS" if not errors else "FAIL", "public_links_checked": checked,
           "not_public": sum(1 for s in fm["symbols"] if s["source"]["status"] == "NOT_PUBLIC"),
           "online": online if online_mode else "NOT_RUN", "errors": errors}
    if pending or pending_ok:
        out["pending_locations_checked"] = pending_ok   # working-tree definitions, no link until a commit is pinned
        out["pending"] = pending
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter-dir", default=None, help="one chapter directory (default: every PUBLISHED chapter)")
    ap.add_argument("--online", action="store_true")
    a = ap.parse_args()
    if a.chapter_dir:
        out = check_dir(a.chapter_dir, a.online)
    else:
        chapters = json.loads((ARCH / "chapters.json").read_text(encoding="utf-8"))["chapters"]
        dirs = [ARCH / c["route"].strip("/") for c in chapters if c["status"] == "PUBLISHED" and c.get("route")]
        per = {d.name: check_dir(d, a.online) for d in dirs}
        out = {"status": "PASS" if all(r["status"] == "PASS" for r in per.values()) else "FAIL", "chapters": per}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
