"""Maintain PUBLIC_PENDING source locations and pin them to a public commit (plan §4.3 P6, §4.4).

A chapter can be published while its public code is still on a branch: its function map then records
PUBLIC_PENDING entries (path, optional line range, no URL). This tool keeps those entries honest and turns
them into PUBLIC_VERIFIED links once the public commit exists. It never reads private sources.

  --relocate         re-find every PENDING (and VERIFIED) definition in the WORKING TREE and rewrite its line
                     range: Python definitions by AST (def / class / assignment), statement anchors by text
  --commit SHA       for a commit that already contains the files: verify each PENDING definition at that
                     commit (git show + the same check as check_source_links.py) and convert it to
                     PUBLIC_VERIFIED with a fixed-commit GitHub URL; public_release.json.public_source gets
                     the commit (approved=false until the instructor approves the release)
  --dry-run          print the result without writing

usage: python architecture/scripts/pin_source_links.py --chapter-dir architecture/chapter04 --relocate
       python architecture/scripts/pin_source_links.py --chapter-dir architecture/chapter04 --commit <40-hex>
After either change, re-run build_standalone.py and the validators.
"""
import argparse
import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path

from check_source_links import defined_in_range, git_show

ARCH = Path(__file__).resolve().parents[1]
ROOT = ARCH.parent
REPO = "GilbertMoon/ai-agent-practice"
REPO_URL = "https://github.com/GilbertMoon/ai-agent-practice"
BASE_RE = re.compile(r"^((?:completed-examples|book/lessons)/advanced-rag/chapter\d{2})/")


def locate(text, path, name):
    """(start, end) of the symbol in text, or None. Mirrors check_source_links.defined_in_range."""
    ident = name.split("(")[0].split(" ")[0]
    if path.endswith(".py"):
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == ident:
                return node.lineno, node.end_lineno
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == ident for t in node.targets):
                return node.lineno, node.end_lineno
    for i, line in enumerate(text.splitlines(), 1):   # statement / decision anchors: the line that holds them
        if name in line:
            return i, i
    return None


def dump(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def relocate(fm):
    report = {"moved": [], "unchanged": 0, "pending": []}
    for s in fm["symbols"]:
        src = s["source"]
        if src["status"] not in ("PUBLIC_PENDING", "PUBLIC_VERIFIED"):
            continue
        if src["status"] == "PUBLIC_VERIFIED":
            continue   # pinned to a commit: never rewritten from the working tree
        f = ROOT / src["path"]
        if not f.is_file():
            report["pending"].append({"symbol_id": s["symbol_id"], "path": src["path"], "reason": "file missing"})
            src.pop("start_line", None), src.pop("end_line", None)
            continue
        hit = locate(f.read_text(encoding="utf-8"), src["path"], s["name"])
        if not hit:
            report["pending"].append({"symbol_id": s["symbol_id"], "path": src["path"], "reason": f"'{s['name']}' not found"})
            src.pop("start_line", None), src.pop("end_line", None)
            continue
        if (src.get("start_line"), src.get("end_line")) != hit:
            report["moved"].append({"symbol_id": s["symbol_id"], "from": [src.get("start_line"), src.get("end_line")],
                                    "to": list(hit)})
            src["start_line"], src["end_line"] = hit
            # keep key order stable: status, path, start_line, end_line, (doc_url)
            doc = src.pop("doc_url", None)
            if doc is not None:
                src["doc_url"] = doc
        else:
            report["unchanged"] += 1
    return report


def pin(fm, rel, commit):
    errors, done = [], 0
    bases = Counter()
    for s in fm["symbols"]:
        src = s["source"]
        if src["status"] != "PUBLIC_PENDING":
            continue
        if "start_line" not in src:
            errors.append(f"{s['symbol_id']}: no line range (run --relocate first)")
            continue
        text = git_show(commit, src["path"])
        if text is None:
            errors.append(f"{s['symbol_id']}: {src['path']} not found at {commit}")
            continue
        ok, how = defined_in_range(text, src["path"], s["name"], src["start_line"], src["end_line"])
        if not ok:
            errors.append(f"{s['symbol_id']}: '{s['name']}' not in {src['path']}#L{src['start_line']}-L{src['end_line']} at {commit} ({how})")
            continue
        doc = src.pop("doc_url", None)
        src.update(status="PUBLIC_VERIFIED",
                   url=f"{REPO_URL}/blob/{commit}/{src['path']}#L{src['start_line']}-L{src['end_line']}")
        if doc is not None:
            src["doc_url"] = doc
        bases[BASE_RE.match(src["path"]).group(1)] += 1
        done += 1
    if not errors and done:
        rel["public_source"] = {"repo": REPO, "commit": commit, "base_path": bases.most_common(1)[0][0], "approved": False}
    return errors, done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter-dir", required=True)
    ap.add_argument("--relocate", action="store_true")
    ap.add_argument("--commit")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cdir = Path(a.chapter_dir)
    fm = json.loads((cdir / "public_function_map.json").read_text(encoding="utf-8"))
    rel = json.loads((cdir / "public_release.json").read_text(encoding="utf-8"))
    out, status = {}, 0
    if a.relocate:
        out["relocate"] = relocate(fm)
    if a.commit:
        if not re.fullmatch(r"[0-9a-f]{40}", a.commit):
            ap.error("--commit must be a 40-hex commit id")
        errors, done = pin(fm, rel, a.commit)
        out["pin"] = {"converted": done, "errors": errors}
        status = 1 if errors else 0
    if not (a.relocate or a.commit):
        ap.error("nothing to do: give --relocate and/or --commit")
    if status == 0 and not a.dry_run:
        dump(cdir / "public_function_map.json", fm)
        if a.commit:
            dump(cdir / "public_release.json", rel)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return status


if __name__ == "__main__":
    sys.exit(main())
