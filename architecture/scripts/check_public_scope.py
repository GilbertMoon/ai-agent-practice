"""Public scope check (plan §16): generic secret/private-pattern scan + publish allowlist.

Only generic patterns live here. Private identifiers (SHAs, internal paths) are checked separately in the
private environment against these public artefacts; that list is never stored in this repository.

Private names (repositories, folders, lecture-script files) are matched from an extra pattern file kept
outside the repository: --extra-patterns FILE or env AX_EXTRA_PATTERNS (one regex per line, '#' comments).

usage: python architecture/scripts/check_public_scope.py [--git-range BASE..HEAD] [--extra-patterns FILE]
"""
import argparse
import os
import json
import re
import subprocess
import sys
from pathlib import Path

ARCH = Path(__file__).resolve().parents[1]
ROOT = ARCH.parent
COMPLETED = ROOT / "completed-examples" / "advanced-rag" / "chapter02"

# files that may be deployed to Pages (relative to architecture/)
DEPLOY_ALLOW = [re.compile(p) for p in (
    r"^index\.html$", r"^chapters\.json$", r"^shared/[a-z0-9_-]+\.(css|js)$",
    r"^chapter\d{2}/(index|standalone)\.html$", r"^chapter\d{2}/public_[a-z_]+\.json$",
    r"^chapter\d{2}/figures/building_blocks\.svg$")]
# files that may exist under architecture/ in the repository
REPO_ALLOW = DEPLOY_ALLOW + [re.compile(p) for p in (
    r"^[A-Z_]+\.md$", r"^schemas/[a-z_]+\.schema\.json$", r"^scripts/[a-z_]+\.py$", r"^tests/.+\.(py|json|html|md)$",
    r"^\.git(ignore|attributes)$")]
PATTERNS = {
    "openai_key": r"sk-[A-Za-z0-9_-]{20,}", "langsmith_key": r"lsv2_[A-Za-z0-9_]{20,}",
    "github_token": r"gh[pousr]_[A-Za-z0-9]{30,}", "jwt": r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.",
    "pg_url": r"postgres(?:ql)?://[^\s\"']+", "private_key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "env_assignment": r"(?m)^\s*(?:OPENAI_API_KEY|DB_PASSWORD|POC_TOKEN|LANGSMITH_API_KEY|SUPABASE_[A-Z_]*KEY)\s*=\s*\S+",
    "vercel_deployment": r"[a-z0-9-]+-[a-z0-9]{9}-[a-z0-9-]+\.vercel\.app|dpl_[A-Za-z0-9]{10,}",
    "local_abs_path": r"(?i)\b[A-Z]:[\\/]+Users[\\/]|/Users/[a-z]|/home/[a-z]",
    "email": r"(?<![A-Za-z0-9._%+-])(?!noreply@)[A-Za-z0-9._%+-]+@(?!example\.|users\.noreply\.github\.com)[A-Za-z0-9.-]+\.[a-z]{2,}",
    "internal_review_id": r"CH0\d-[A-Z]+-\d{3}",
}
# Reviewed, approved exceptions: (file, rule, exact match). Keep this list short and justified.
EXCEPTIONS = {
    # byte-identical public copy (instructor-approved); a code comment cites a review item label, not a secret/path/SHA
    ("completed-examples/api/index.py", "internal_review_id", "CH02-SEC-001"),
}
URL_RE = re.compile(r"https?://[^\s\"'<>)\]\\]+")
URL_ALLOW = [re.compile(p) for p in (
    r"^https://github\.com/GilbertMoon/ai-agent-practice(/|$)", r"^https://gilbertmoon\.github\.io/ai-agent-practice/",
    r"^https://python\.langchain\.com/", r"^https://docs\.smith\.langchain\.com/", r"^https://supabase\.com/docs/",
    r"^https://platform\.openai\.com/docs/", r"^http://www\.w3\.org/2000/svg$", r"^https://json-schema\.org/",
    r"^http://127\.0\.0\.1", r"^http://localhost", r"^https://example\.com/$")]


def scan_text(name, text, findings, check_urls=True):
    for key, pat in PATTERNS.items():
        for m in re.finditer(pat, text):
            findings.append({"file": name, "rule": key, "match": m.group(0)[:60]})
    if check_urls:
        # regex sources (schemas, scripts) escape dots: compare the unescaped form
        for m in URL_RE.finditer(text.replace("\\\\.", ".").replace("\\.", ".")):
            url = m.group(0).rstrip(".,;")
            if not any(p.match(url) for p in URL_ALLOW):
                findings.append({"file": name, "rule": "url_not_allowlisted", "match": url[:100]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--git-range", help="also scan commit messages and diffs in BASE..HEAD")
    ap.add_argument("--extra-patterns", default=os.environ.get("AX_EXTRA_PATTERNS"))
    a = ap.parse_args()
    if a.extra_patterns:
        lines = Path(a.extra_patterns).read_text(encoding="utf-8").splitlines()
        for i, pat in enumerate(x.strip() for x in lines):
            if pat and not pat.startswith("#"):
                PATTERNS[f"private_ref_{i}"] = pat
    findings, files = [], []
    for p in sorted(ARCH.rglob("*")):
        if p.is_dir() or "__pycache__" in p.parts or ".pytest_cache" in p.parts:
            continue
        rel = p.relative_to(ARCH).as_posix()
        files.append(rel)
        if not any(r.match(rel) for r in REPO_ALLOW):
            findings.append({"file": rel, "rule": "file_not_allowlisted", "match": rel})
        if p.suffix in (".html", ".js", ".css", ".json", ".svg", ".md", ".py"):
            # this script and the plan legitimately describe the patterns
            if rel in ("scripts/check_public_scope.py", "DEVELOPMENT_PLAN.md") or rel.startswith("tests/security/"):
                continue
            scan_text(rel, p.read_text(encoding="utf-8"), findings)
    if COMPLETED.exists():
        for p in sorted(COMPLETED.rglob("*")):
            if p.is_file():
                scan_text("completed-examples/" + p.relative_to(COMPLETED).as_posix(),
                          p.read_text(encoding="utf-8"), findings, check_urls=False)
    if a.git_range:
        log = subprocess.run(["git", "log", "--format=%H%n%B", a.git_range], cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8").stdout
        scan_text("git-log:" + a.git_range, log, findings, check_urls=False)
        branches = subprocess.run(["git", "branch", "--show-current"], cwd=ROOT, capture_output=True, text=True).stdout
        scan_text("git-branch", branches, findings, check_urls=False)
    findings = [f for f in findings if (f["file"], f["rule"], f["match"]) not in EXCEPTIONS]
    deploy = [f for f in files if any(r.match(f) for r in DEPLOY_ALLOW)]
    out = {"status": "PASS" if not findings else "FAIL", "files_scanned": len(files), "deploy_files": deploy,
           "findings": findings}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
