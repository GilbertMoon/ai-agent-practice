"""산업안전 공개 PDF 코퍼스(D01~D20) 목록과 원문 내려받기.

- 원문 PDF는 저장소에 넣지 않는다(재배포 조건 미확인 → DATA.md). data/corpus/manifest.json의 공식 URL에서 각자 받는다.
- 받은 파일은 manifest의 sha256과 비교한다. 다르면 저장하지 않는다(출처 사이트가 파일을 바꾼 경우 → 강사에게 알림).
  sha256이 등록되지 않은 문서(D18, 수동 받기)는 대조하지 않고 '미등록'으로 표시한다.
- 이미 있는 파일은 다시 받지 않고 sha256만 확인한다.

    python -m app.indexing.corpus fetch --sample        # 실습용 7개
    python -m app.indexing.corpus fetch                 # 직접 링크가 있는 전체(D18은 수동)
    python -m app.indexing.corpus verify                # 받은 파일 sha256 확인만
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import httpx

from app.config import DATA_DIR, get_settings

MANIFEST = DATA_DIR / "corpus" / "manifest.json"
SAMPLE_DOCS = ["D05", "D06", "D08", "D12", "D13", "D15", "D17"]   # 짧고 내용 밀도가 높은 실습용 문서(추락·비계·사고사례·점검표)


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


NO_HASH = "sha256 미등록 — 대조 생략"   # manifest에 sha256이 없는 문서(D18, 수동 받기): 같은 파일인지 확인할 수 없다


def _check(d: dict, path: Path) -> str:
    if not d.get("sha256"):
        return NO_HASH
    return "sha256 OK" if sha256(path) == d["sha256"] else "SHA256_MISMATCH"


def _docs(ids: list[str] | None) -> list[dict]:
    return [d for d in load_manifest()["documents"] if not ids or d["document_id"] in ids]


def verify(ids: list[str] | None = None) -> list[dict]:
    s = get_settings()
    out = []
    for d in _docs(ids):
        p = s.corpus_dir / d["filename"]
        row = {"document_id": d["document_id"], "title": d["title"]}
        if not p.exists():
            if d["fetch"] != "script":          # 수동(선택) 문서(D18)는 없어도 실패가 아니다
                out.append({**row, "status": "MANUAL", "check": f"직접 링크 없음(선택 문서) → {d['source_url']}"})
            else:
                out.append({**row, "status": "MISSING", "check": ""})
            continue
        out.append({**row, "status": "EXISTS", "check": _check(d, p)})
    return out


def fetch(ids: list[str] | None = None) -> list[dict]:
    s = get_settings()
    s.corpus_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with httpx.Client(follow_redirects=True, timeout=180,
                      headers={"User-Agent": "Mozilla/5.0 (education corpus fetch)"}) as client:
        for d in _docs(ids):
            target = s.corpus_dir / d["filename"]
            row = {"document_id": d["document_id"], "title": d["title"]}
            if target.exists():
                results.append({**row, "status": "EXISTS", "check": _check(d, target)})
                continue
            if d["fetch"] != "script":
                results.append({**row, "status": "MANUAL", "check": f"직접 링크 없음(선택 문서) → {d['source_url']}"})
                continue
            try:
                r = client.get(d["download_url"])
            except httpx.HTTPError as exc:
                results.append({**row, "status": "ERROR", "check": type(exc).__name__})
                continue
            if r.status_code != 200 or r.content[:5] != b"%PDF-":
                results.append({**row, "status": "NOT_PDF", "check": f"HTTP {r.status_code}"})
                continue
            if d.get("sha256") and hashlib.sha256(r.content).hexdigest() != d["sha256"]:
                results.append({**row, "status": "SHA256_MISMATCH", "check": "공식 출처 파일이 바뀌었습니다(저장 안 함)"})
                continue
            tmp = target.with_suffix(".part")
            tmp.write_bytes(r.content)
            tmp.replace(target)
            results.append({**row, "status": "DOWNLOADED", "check": "sha256 OK" if d.get("sha256") else NO_HASH})
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["fetch", "verify"])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--sample", action="store_true")
    g.add_argument("--ids", nargs="+")
    a = ap.parse_args()
    ids = SAMPLE_DOCS if a.sample else a.ids
    res = fetch(ids) if a.command == "fetch" else verify(ids)
    for r in res:
        print(f"  {r['document_id']}  {r['status']:<16} {r['check']}  {r['title']}")
    ok_status = ("DOWNLOADED", "EXISTS", "MANUAL")
    bad = [r for r in res if r["status"] not in ok_status or r["check"] == "SHA256_MISMATCH"]
    manual = [r for r in res if r["status"] == "MANUAL"]   # 수동 받기 문서는 '확인'에 세지 않고 따로 표시
    print(f"원문 폴더: {get_settings().corpus_dir}")
    print(f"FETCH: {'PASS' if not bad else 'FAIL'} — {len(res) - len(bad) - len(manual)}/{len(res)}개 확인"
          + (f", 수동 {len(manual)}" if manual else "")
          + ("" if not bad else f", 문제 문서: {', '.join(r['document_id'] for r in bad)}"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
