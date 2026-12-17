"""Chapter 05 실습 점검 실행기: 기본 실습 명령을 차례로 실행하고 강의안 PASS 기준과 비교한다.

외부 API·모델·DB를 쓰지 않는다. 실행기는 실습 파일을 고치지 않으며, --record로 지정한 새 파일만 쓴다.
사용법: python check_ch05.py [--lab <ch05_graph_lab.py 경로>] [--record <새 기록 파일.md>]
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CH05 = ROOT / "book" / "lessons" / "advanced-rag" / "chapter05"
LEGACY, SHARED = CH05 / "lesson20_lab.py", CH05 / "ch05_graph_lab.py"
PERSONAL = Path.home() / "ch05-work" / "ch05_graph_lab.py"
# 사람이 직접 읽거나 답해야 해서 실행기가 판정하지 않는 항목
MANUAL = {"S01": "환경 확인", "S01-A": "실습 파일 만들기", "S05": "Node 코드 읽기", "S07": "compile과 invoke 구분",
          "S10": "원 질문 보존", "D1": "전략 선택", "S16": "Starter Kit 회귀(강의안 STEP 16 명령)"}


def run(script, *args):
    """자식 프로세스로 실행한다. 자동 추적은 끄고 출력은 UTF-8로 고정한다."""
    off = {name: "false" for name in ("LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING",
                                      "LANGCHAIN_TRACING")}
    env = {**os.environ, **off, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=CH05, env=env, timeout=120)


def ok_json(p):
    """정상 종료한 명령의 JSON 출력."""
    if p.returncode != 0:
        raise AssertionError(f"종료 코드 {p.returncode}")
    return json.loads(p.stdout)


def last_json(p):
    """여러 줄 출력에서 마지막 줄의 JSON."""
    return json.loads(p.stdout.strip().splitlines()[-1])


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def statuses(trace):
    return [t["status"] for t in trace]


def s02(lab):
    need(ok_json(run(LEGACY, "compare"))["equal"] is True, "equal이 true가 아니다")
    return "직접 실행과 Graph 결과가 같다"


def s03(lab):
    out = ok_json(run(lab, "state"))
    need({"draft", "selected"} <= set(out["not_in_output"]), "내부 필드가 출력에 섞였다")
    return f"내부 필드 {len(out['not_in_output'])}개는 출력에 없다"


def s04(lab):
    out = ok_json(run(lab, "reducer"))
    got = out["with_reducer"]["events"], out["no_reducer"]["events"]
    need(got == (["A", "B"], ["B"]), f"events {got}")
    return "Reducer 있음 [A, B], 없음 [B]"


def s06(lab):
    for args, nodes in ((("diagram",), ("retrieve", "generate", "validate")),
                        (("diagram", "--graph", "indexing"), ("check_file", "load", "split", "embed", "store", "verify"))):
        p = run(lab, *args)
        need(p.returncode == 0, f"종료 코드 {p.returncode}")
        for a, b in zip(("__start__", *nodes), (*nodes, "__end__")):
            need(f"{a} --> {b};" in p.stdout, f"Edge {a} → {b} 없음")
    return "두 그래프의 고정 Edge가 모두 있다"


def s08(lab):
    codes = [run(LEGACY, "ask", "--question", " ").returncode, run(lab, "ask", "--question", " ").returncode]
    need(codes == [2, 2], f"종료 코드 {codes}")
    return "빈 질문은 두 파일 모두 종료 코드 2"


def s08a(lab):
    want = {"none": "ACTIVE", "duplicate": "SKIPPED", "parse": "ERROR", "embed": "ERROR", "verify": "FAILED"}
    got = {fault: ok_json(run(lab, "index", "--fault", fault))["status"] for fault in want}
    need(got == want, f"{got}")
    return "적재 5경우: " + " / ".join(got.values())


def s09(lab):
    out = ok_json(run(LEGACY, "ask"))
    need(out["hits"] and len(out["sources"]) < len(out["hits"]), "후보와 인용이 구분되지 않는다")
    return f"후보 {len(out['hits'])}개, 인용 {len(out['sources'])}개"


def s11(lab):
    q = "안전대 실제 수량과 관리 절차"
    wide, narrow = (ok_json(run(LEGACY, "ask", "--question", q, "--k", k)) for k in ("3", "1"))
    need((len(wide["sources"]), narrow["abstained"]) == (2, True), "복합 질문 결과가 다르다")
    return "복합 질문: k=3 인용 2개, k=1 보류"


def s12(lab):
    need(ok_json(run(LEGACY, "ask", "--question", "날씨"))["status"] == "ABSTAINED", "보류하지 않았다")
    return "지원하지 않는 질문은 보류"


def s12a(lab):
    cases = {"B동 소화기 수량": "VALUE_NOT_FOUND", "C동 크레인 정격 하중": "NO_EVIDENCE", "A동 안전대 수량": "AMBIGUOUS"}
    for question, want in cases.items():
        out = ok_json(run(lab, "ask", "--question", question))
        need((out["evidence_status"], out["model_calls"]) == (want, 0), f"{question}: {out['evidence_status']}")
    out = ok_json(run(lab, "ask", "--fault", "citation"))
    need((out["code"], out["sources"]) == ("CITATION_NOT_ALLOWED", []), "조작한 인용이 통과했다")
    return "보류 3종 모델 0회, 조작한 인용 거부"


def s13(lab):
    order = [name for chunk in ok_json(run(LEGACY, "stream")) for name in chunk]
    need(order == ["retrieve", "generate", "validate"], f"{order}")
    return " → ".join(order)


def s14(lab):
    want = {"retrieve": ["ERROR", "SKIPPED", "SKIPPED"], "generate": ["OK", "ERROR", "SKIPPED"],
            "citation": ["OK", "OK", "REJECTED"]}
    got = {f: statuses(ok_json(run(LEGACY, "ask", "--fault", f))["trace"]) for f in want}
    need(got == want, f"{got}")
    return "실패 3종의 trace가 강의안과 같다"


def s14a(lab):
    p = run(lab, "matrix")
    out = last_json(p)
    need(p.returncode == 0 and out["passed"] == out["total"] >= 14, f"{out['passed']}/{out['total']}")
    return f"{out['passed']}/{out['total']} PASS"


def s15(lab):
    rows = ok_json(run(LEGACY, "evaluate"))["rows"]
    need(len(rows) == 5 and all(r["equivalent"] for r in rows), "평가 5행이 모두 같지 않다")
    p = subprocess.run([sys.executable, "-m", "unittest", "test_lesson20_lab"], cwd=CH05, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=120)
    ran = re.search(r"Ran (\d+) tests", p.stderr)
    need(p.returncode == 0 and ran and ran[1] == "14", "자동 테스트 14개가 통과하지 않았다")
    return "평가 5행 동등, 자동 테스트 14개 통과"


def s15a(lab):
    p = run(lab, "compare", "--repeat", "1")
    need(p.returncode == 0, f"종료 코드 {p.returncode}")
    out = json.loads(p.stdout[p.stdout.rindex("\n{\n") + 1:])
    need(out["equal"] == out["total"] >= 18, f"{out['equal']}/{out['total']}")
    return f"{out['equal']}/{out['total']} 동등"


def s15b(lab):
    p = run(lab, "mutate")
    need(p.returncode == 0, f"종료 코드 {p.returncode}")
    out = last_json(p)
    need(out["killed"] >= 6 and out["total"] >= 7, f"{out['killed']}/{out['total']}")
    return f"변이 {out['killed']}/{out['total']} 검출"


CHECKS = {"S02": s02, "S03": s03, "S04": s04, "S06": s06, "S08": s08, "S08-A": s08a, "S09": s09, "S11": s11,
          "S12": s12, "S12-A": s12a, "S13": s13, "S14": s14, "S14-A": s14a, "S15": s15, "S15-A": s15a, "S15-B": s15b}


def run_checks(lab):
    rows = []
    for step, check in CHECKS.items():
        try:
            rows.append((step, "PASS", check(lab)))
        except Exception as exc:          # 한 항목이 실패해도 나머지를 계속 점검한다
            rows.append((step, "FAIL", f"{type(exc).__name__}: {exc}"[:200]))
    return rows


def record_text(rows):
    lines = ["# Chapter 05 실습 점검 기록", "", "| ID | 판정 | 실제 결과 |", "|---|---|---|"]
    lines += [f"| {s} | {v} | {' '.join(m.split()).replace('|', '/')} |" for s, v, m in rows]
    lines += [f"| {s} | NOT_RUN | 직접 기록: {m} |" for s, m in MANUAL.items()]
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(prog="check_ch05.py")
    p.add_argument("--lab", type=Path, help="점검할 ch05_graph_lab.py (기본: 개인 파일, 없으면 공개 사본)")
    p.add_argument("--record", type=Path, help="결과를 적을 새 파일(이미 있으면 덮어쓰지 않는다)")
    a = p.parse_args(argv)
    lab = (a.lab or (PERSONAL if PERSONAL.is_file() else SHARED)).resolve()
    if not lab.is_file():
        p.error("--lab 파일이 없다")
    if a.record and a.record.exists():
        p.error("--record 파일이 이미 있다. 다른 이름을 쓴다")
    print("점검 파일:", "공개 사본" if lab == SHARED else "개인 파일", lab.name)
    rows = run_checks(lab)
    for step, verdict, message in rows:
        print(f"{step:6} {verdict}  {message}")
    failures = sum(v == "FAIL" for _, v, _ in rows)
    print(f"자동 점검 {len(rows) - failures}/{len(rows)} PASS · 직접 기록할 항목: {', '.join(MANUAL)}")
    if a.record:
        with a.record.open("x", encoding="utf-8") as f:
            f.write(record_text(rows))
    return 1 if failures else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
