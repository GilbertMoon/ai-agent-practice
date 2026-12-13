"""(유지보수용) 학생 시작 파일과 체크포인트 cp00~cp04를 템플릿 한 벌에서 만든다.

템플릿: tools/kit_src/<경로>.py — TODO 블록 형식
    #@@TODO 2-3
    <미구현 상태 코드: 안내 주석 + raise NotImplementedError(...)>
    #@@SOLUTION
    <완성 코드>
    #@@END
TODO 번호의 앞자리(교시)가 체크포인트 번호 이하이면 완성 코드, 아니면 미구현 코드를 넣는다.
cp00 = 학생 시작 상태, cp01~cp04 = 각 교시 완료 상태(누적).

    python tools/build_kit.py                 # checkpoints/cp00~cp04 갱신(학생 작업 파일은 건드리지 않음)
    python tools/build_kit.py --check         # 템플릿과 체크포인트 cp00~cp04, 학생 작업 파일(backend/app, = cp00)이
                                              # 일치하는지만 검사(불일치 시 exit 1, 아무것도 쓰지 않음)
    python tools/build_kit.py --write-starter # (Kit 배포 전 유지보수자만) 학생 작업 파일도 cp00으로 덮어쓴다

학생은 이 도구를 쓸 필요가 없다. 체크포인트 복구는 scripts/restore-checkpoint.ps1을 쓴다.
"""
from __future__ import annotations

import argparse
import py_compile
import re
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
SRC = KIT / "tools" / "kit_src"
CHECKPOINTS = KIT / "checkpoints"
LEVELS = range(0, 5)
TODO = re.compile(r"^#@@TODO (\d)-(\d)\s*$")


def render(text: str, level: int, name: str) -> str:
    out: list[str] = []
    state, period = None, 0
    for n, line in enumerate(text.splitlines(keepends=True), 1):
        s = line.strip()
        m = TODO.match(s)
        if m:
            if state is not None:
                raise SystemExit(f"{name}:{n} TODO 블록이 닫히지 않았습니다.")
            state, period = "starter", int(m.group(1))
            continue
        if s == "#@@SOLUTION":
            if state != "starter":
                raise SystemExit(f"{name}:{n} SOLUTION 위치 오류")
            state = "solution"
            continue
        if s == "#@@END":
            if state != "solution":
                raise SystemExit(f"{name}:{n} END 위치 오류")
            state = None
            continue
        if state is None or (state == "starter" and period > level) or (state == "solution" and period <= level):
            out.append(line)
    if state is not None:
        raise SystemExit(f"{name}: 파일 끝까지 TODO 블록이 닫히지 않았습니다.")
    return "".join(out)


def build() -> dict[str, dict[int, str]]:
    result: dict[str, dict[int, str]] = {}
    for f in sorted(SRC.rglob("*.py")):
        rel = f.relative_to(SRC).as_posix()
        text = f.read_text(encoding="utf-8")
        result[rel] = {lv: render(text, lv, rel) for lv in LEVELS}
    return result


def _compile(rel: str, text: str) -> None:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / Path(rel).name
        p.write_text(text, encoding="utf-8")
        py_compile.compile(str(p), doraise=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--write-starter", action="store_true")
    ap.add_argument("--write-student-level", type=int, choices=list(LEVELS), help="(유지보수 검증용) 학생 파일을 cpNN 상태로 덮어쓴다")
    a = ap.parse_args()
    built = build()
    problems = []
    for rel, levels in built.items():
        for lv, text in levels.items():
            _compile(rel, text)
            target = CHECKPOINTS / f"cp{lv:02d}" / rel
            current = target.read_text(encoding="utf-8") if target.exists() else None
            if current != text:
                if a.check:
                    problems.append(str(target.relative_to(KIT)))
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text, encoding="utf-8", newline="\n")
        if a.check:
            # 학생 작업 파일(backend/app/...)도 시작 상태(cp00)와 같아야 배포할 수 있다.
            student = KIT / rel
            if (student.read_text(encoding="utf-8") if student.exists() else None) != levels[0]:
                problems.append(f"{rel} (학생 파일 ≠ cp00)")
        elif a.write_starter or a.write_student_level is not None:
            lv = 0 if a.write_starter else a.write_student_level
            (KIT / rel).write_text(levels[lv], encoding="utf-8", newline="\n")
    if a.check:
        print("BUILD-KIT CHECK:", "PASS" if not problems else "FAIL " + ", ".join(problems))
        return 1 if problems else 0
    print(f"BUILD-KIT: {len(built)}개 파일 × 체크포인트 {len(LEVELS)}개 생성"
          + (" (학생 시작 파일 포함)" if a.write_starter else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
