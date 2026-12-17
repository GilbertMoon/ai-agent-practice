"""Chapter 06 실습 점검 실행기: 기본 실습 명령을 차례로 실행하고 강의안 PASS 기준과 비교한다.

외부 API·모델·DB를 쓰지 않는다. 실행기는 실습 파일을 고치지 않으며, --record로 지정한 새 파일만 쓴다.
사용법: python check_ch06.py [--lab <ch06_control_lab.py 경로>] [--record <새 기록 파일.md>]
"""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CH06 = ROOT / "book" / "lessons" / "advanced-rag" / "chapter06"
LEGACY, SHARED = CH06 / "lesson21_lab.py", CH06 / "ch06_control_lab.py"
PERSONAL = Path.home() / "ch06-work" / "ch06_control_lab.py"
# 사람이 직접 읽거나 답해야 해서 실행기가 판정하지 않는 항목
MANUAL = {"S01": "환경 확인", "S01-A": "실습 파일 만들기", "S12": "남길 값·지울 값 나누기",
          "D1": "저장할 값 판단", "S16-회귀": "Starter Kit 회귀(강의안 STEP 16의 둘째 블록)"}
TRACING = ("LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING", "LANGCHAIN_TRACING")
BASE_ROWS = {f"Q{n}" for n in range(1, 7)} | {"T1", "T2", "T3"} | {f"I{n}" for n in range(1, 12)}
BASE_MUTANTS = {"no_reset", "error_to_abstain", "no_owner_check", "truthy_approval", "no_expiry", "no_recheck",
                "write_before_review"}                  # keep_draft는 과제 4에서 다루므로 어느 결과든 받는다
OK_Q, ODD_Q = "A동 안전대 보유 수량", "오늘 날씨 어때"


def run(*args):
    """자식 Python으로 실행한다. 자동 추적은 끄고 출력은 UTF-8로 고정한다. 모든 점검이 이 함수를 거친다."""
    env = {**os.environ, **dict.fromkeys(TRACING, "false"), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=CH06, env=env, timeout=120)


def failure(p):
    """종료 코드와 자식이 남긴 마지막 오류 줄."""
    return f"종료 코드 {p.returncode}: {(p.stderr.strip().splitlines() or ['오류 출력 없음'])[-1]}"


def exited(p):
    """정상 종료를 확인한다."""
    need(p.returncode == 0, failure(p))
    return p


def ok_json(p):
    """정상 종료한 명령의 JSON 출력."""
    return json.loads(exited(p).stdout)


def json_lines(p):
    """한 줄에 JSON 하나씩인 출력. 반환: (앞의 행들, 마지막 요약)."""
    need(p.stdout.strip(), failure(p))
    *rows, total = [json.loads(line) for line in p.stdout.strip().splitlines()]
    return rows, total


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def path(trace):
    """기본 예제의 trace에서 방문한 Node 이름만."""
    return [t["node"] for t in trace]


def s02(lab):
    want = {"안전대 실제 수량": ("COMPLETED", ["route", "retrieve", "generate", "validate"]), "날씨": ("ABSTAINED", ["route", "abstain"])}
    for question, expected in want.items():
        out = ok_json(run(LEGACY, "route", "--question", question))
        need((out["status"], path(out["trace"])) == expected, f"{question}: {out['status']} {path(out['trace'])}")
    return "답변은 Node 4개, 보류는 2개만 방문"


def s03(lab):
    out = ok_json(run(LEGACY, "route", "--fault", "retrieve"))
    need((out["status"], path(out["trace"])) == ("ERROR", ["route", "retrieve"]), f"{out['status']} {path(out['trace'])}")
    return "검색 실패는 ERROR로 끝나고 생성 Node를 방문하지 않는다"


def s04(lab):
    need(ok_json(run(LEGACY, "command")) == {"value": "routed->finished"}, "기본 예제의 Command 결과가 다르다")
    got = ok_json(run(lab, "command"))
    need(got == {"command_only": ["decide", "left"], "command_plus_fixed_edge": ["decide", "left", "right"]}, f"{got}")
    return "고정 Edge가 남아 있으면 right도 실행된다"


def s04a(lab):
    p = run(lab, "compare")
    rows, total = json_lines(p)
    need(len(rows) >= 9 and total == {"equal": len(rows) - 1, "total": len(rows)} and p.returncode == 1, f"{total}, 종료 코드 {p.returncode}")
    need([(r["question"], r["diff"]) for r in rows if r["diff"]] == [(ODD_Q, ["evidence_status"])], "정해 둔 차이가 아닌 행이 있다")
    need(all(r["fixed_nodes"] > r["conditional_nodes"] for r in rows), "조건 그래프의 방문 Node가 적지 않다")
    dotted = [line for line in exited(run(lab, "diagram")).stdout.splitlines() if "-.->" in line]
    need(len(dotted) >= 7, f"조건 Edge {len(dotted)}개")
    return f"{total['equal']}/{total['total']} 같음(정해 둔 차이 1건), 조건 Edge {len(dotted)}개"


def s05(lab):
    out = ok_json(run(LEGACY, "checkpoint"))
    got = {n: (out[n]["status"], out[n]["history"], [s["document_id"] for s in out[n]["sources"]], out[n]["history_count"], out[n]["next"]) for n in "AB"}
    need(got == {"A": ("COMPLETED", ["안전대 실제 수량"], ["FALL-01"], 6, []), "B": ("COMPLETED", ["안전대 필요 수량"], ["FALL-02"], 6, [])}, f"{got}")
    return "두 Thread의 질문과 출처가 나뉘어 있다"


def s06(lab):
    rows = [json.loads(line) for line in exited(run(lab, "history")).stdout.splitlines()]
    want = [[], ["close_turn"], ["validate"], ["generate"], ["retrieve"], ["open_turn"], ["__start__"]]
    need([r["next"] for r in rows] == want and [r["step"] for r in rows] == list(range(5, -2, -1)), f"{rows}")
    return "Checkpoint 7개, 맨 위가 최신"


def s07(lab):
    need(ok_json(run(LEGACY, "isolation")) == {"cross_access": "BLOCKED"}, "기본 예제에서 남의 Thread가 열렸다")
    out = ok_json(run(lab, "threads"))
    need(out["lee_opens_t-1"] == out["lee_opens_unknown"] == "PermissionError: THREAD_ACCESS_DENIED", f"{out}")
    return "남의 Thread와 없는 Thread에 같은 답"


def s08(lab):
    out = ok_json(run(LEGACY, "restart"))
    need((out["old"]["history_count"], out["fresh"]["history_count"], out["persistence"]) == (6, 0, "memory_only"), f"{out}")
    out = ok_json(run(lab, "restart"))
    need(out == {"old_turns": 1, "new_before_open": "PermissionError: THREAD_ACCESS_DENIED", "new_state_after_open": {}}, f"{out}")
    return "새 saver에는 이전 상태가 없다"


def s09(lab):
    out = ok_json(run(LEGACY, "memory"))
    snap, last = out["snapshot"], out["last"]
    need(snap["history"] == ["안전대 실제 수량", "안전대 필요 수량", "날씨"] and snap["context_preview"] == snap["history"][1:], f"{snap['history']}")
    need([[s["document_id"] for s in h["sources"]] for h in snap["source_history"]] == [["FALL-01"], ["FALL-02"]], "출처 이력이 다르다")
    need((last["status"], last["sources"], last["hits"], len(last["trace"])) == ("ABSTAINED", [], [], 2), "마지막 턴에 이전 값이 남았다")
    return "기록 3개, 이력 2개, 마지막 턴의 현재 출처 0건"


def s09a(lab):
    good, bad = (ok_json(run(lab, "chat", *flag))["turns"][1] for flag in ((), ("--no-reset",)))
    need((good["status"], good["hits"], good["evidence_status"], good["model_calls"], len(good["trace"])) == ("ABSTAINED", [], None, 0, 3), f"정상: {good}")
    need((bad["status"], bad["evidence_status"], bad["model_calls"], len(bad["trace"])) == ("ABSTAINED", "SUFFICIENT", 1, 8), f"초기화 끔: {bad}")
    return "초기화를 끄면 이전 턴의 근거와 호출 수가 섞인다"


def s10(lab):
    out = ok_json(run(lab, "chat", "--question", OK_Q, "--question", "A동 사다리 점검 주기", "--fault", "retrieve"))
    first, second = out["turns"]
    need((first["status"], second["status"], second["answer"], second["code"]) == ("ERROR", "COMPLETED", "30일", None), f"{first['status']} {second}")
    need((out["source_history"], [t.split(" → ")[1] for t in out["turn_history"]]) == (["LADDER-01"], ["ERROR", "COMPLETED"]), f"{out['source_history']} {out['turn_history']}")
    return "오류 턴 다음 턴이 정상이고 이력에는 인용한 출처만 있다"


def s11(lab):
    lines = [json.loads(line) for line in exited(run(LEGACY, "stream")).stdout.splitlines()]
    need([r["node"] for r in lines] == ["route", "retrieve", "generate", "validate"], f"{lines}")
    need(all(set(r) <= {"node", "status", "error_code"} for r in lines), "이벤트에 다른 값이 들어 있다")
    lines = [line.split(": ") for line in exited(run(lab, "stream", "--fault", "retrieve")).stdout.splitlines()]
    need([x[0] for x in lines] == ["open_turn", "retrieve", "close_turn"], f"{lines}")
    need(all(len(x) == 2 and re.fullmatch(r"[a-z_]+(,[a-z_]+)*", x[1]) for x in lines), "이벤트에 키 이름이 아닌 값이 들어 있다")
    return "이벤트에는 이름·상태·코드·키 이름만 있다"


def s13(lab):
    before = ok_json(run(LEGACY, "approval", "--decision", "approve"))["before"]
    need((before["status"], before["published"], before["pending"]) == ("WAITING", 0, True), f"{before}")
    w = ok_json(run(lab, "index"))["waiting"]
    need((w["status"], w["next"], w["embedding_calls"], w["writes"]) == ("WAITING_APPROVAL", ["review"], 0, 0), f"{w}")
    return "승인 전 임베딩 0회, 저장 0회"


def final_of(lab, *args):
    out = ok_json(run(lab, "index", *args))
    f = out["final"]
    return out["resume"], f["status"], f["code"], f["embedding_calls"], f["writes"], f["active"]


def s14(lab):
    need(final_of(lab) == ("accepted", "ACTIVE", None, 1, 1, True), "승인 결과가 다르다")
    need(final_of(lab, "--decision", "reject") == ("accepted", "REJECTED", "REJECTED_BY_REVIEWER", 0, 0, False), "거절 결과가 다르다")
    need(ok_json(run(lab, "index"))["final"]["review_runs"] == 2, "review 실행 수가 2가 아니다")
    return "승인은 저장 1회, 거절은 0회, review는 2회 실행"


def s15(lab):
    want = {("--decision", "yes"): ("ValueError: DECISION_INVALID", "WAITING_APPROVAL", 0),
            ("--owner", "lee"): ("PermissionError: THREAD_ACCESS_DENIED", "WAITING_APPROVAL", 0),
            ("--again",): ("ValueError: NO_PENDING_APPROVAL", "ACTIVE", 1)}
    for args, expected in want.items():
        resume, status, _code, _calls, writes, _active = final_of(lab, *args)
        need((resume, status, writes) == expected, f"{' '.join(args)}: {resume} {status} 저장={writes}")
    p = run("-m", "unittest", "test_lesson21_lab")
    ran = re.search(r"Ran (\d+) tests", p.stderr)
    need(p.returncode == 0 and ran and ran[1] == "20", "자동 테스트 20개가 통과하지 않았다")
    return "잘못된 승인 3종 차단, 자동 테스트 20개 통과"


def s15a(lab):
    stale = ("accepted", "REJECTED", "APPROVAL_STALE", 0, 0, False)
    want = {"none": ("accepted", "ACTIVE", None, 1, 1, True), "expired": ("accepted", "REJECTED", "APPROVAL_EXPIRED", 0, 0, False),
            "file_changed": stale, "config_changed": stale, "verify": ("accepted", "FAILED", "VERIFY_FAILED", 1, 1, False),
            "duplicate": ("not needed", "SKIPPED", "DUPLICATE", 0, 0, True), "parse": ("not needed", "ERROR", "PARSE_FAILED", 0, 0, False)}
    for scenario, expected in want.items():
        got = final_of(lab, "--scenario", scenario)
        need(got == expected, f"{scenario}: {got}")
    return "7경우의 상태·사유·호출 수가 강의안과 같다"


def s15b(lab):
    p = run(lab, "matrix")
    rows, out = json_lines(p)
    missing = BASE_ROWS - {r["id"] for r in rows}
    need(not missing, f"기본 행이 없다 {sorted(missing)}")
    need(p.returncode == 0 and out["passed"] == out["total"], f"{out['passed']}/{out['total']}")
    rows, killed = json_lines(exited(run(lab, "mutate")))
    caught = {r["mutant"] for r in rows if r["result"] == "KILLED"}
    need(BASE_MUTANTS <= caught, f"잡지 못한 기본 변이 {sorted(BASE_MUTANTS - caught)}")
    return f"매트릭스 {out['passed']}/{out['total']} PASS, 변이 {killed['killed']}/{killed['total']} 검출"


def s16(lab):
    columns = ("answer_correct", "evidence_ids_correct", "abstention_correct")
    rows = ok_json(run(LEGACY, "evaluate"))["rows"]
    need(len(rows) == 5 and all(r[c] is True for r in rows for c in columns), "평가 5행이 모두 True가 아니다")
    return "공통 평가 5문항의 세 열 모두 True"


CHECKS = {"S02": s02, "S03": s03, "S04": s04, "S04-A": s04a, "S05": s05, "S06": s06, "S07": s07, "S08": s08, "S09": s09,
          "S09-A": s09a, "S10": s10, "S11": s11, "S13": s13, "S14": s14, "S15": s15, "S15-A": s15a, "S15-B": s15b, "S16": s16}


def run_checks(lab, steps=tuple(CHECKS)):
    rows = []
    for step in steps:
        check = CHECKS[step]
        try:
            rows.append((step, "PASS", check(lab)))
        except Exception as exc:          # 한 항목이 실패해도 나머지를 계속 점검한다
            rows.append((step, "FAIL", f"{type(exc).__name__}: {exc}"[:200]))
    return rows


def target(lab):
    if lab == SHARED:
        return "공개 사본 ch06_control_lab.py" + ("" if PERSONAL.is_file() else " (개인 파일이 없어 공개 사본을 점검함)")
    return "개인 파일 " + lab.name


def record_text(rows, lab):
    lines = ["# Chapter 06 실습 점검 기록", "",
             f"- 점검 파일: {target(lab)}, SHA-256 앞 12자리 `{hashlib.sha256(lab.read_bytes()).hexdigest()[:12]}`",
             f"- 실행 일시: {datetime.now().astimezone():%Y-%m-%d %H:%M %z}",
             f"- Python {sys.version.split()[0]}, langgraph {importlib.metadata.version('langgraph')}", "",
             "| ID | 판정 | 실제 결과 |", "|---|---|---|"]
    lines += [f"| {s} | {v} | {' '.join(m.split()).replace('|', '/')} |" for s, v, m in rows]
    lines += [f"| {s} | NOT_RUN | 직접 기록: {m} |" for s, m in MANUAL.items()]
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(prog="check_ch06.py")
    p.add_argument("--lab", type=Path, help="점검할 ch06_control_lab.py (기본: 개인 파일, 없으면 공개 사본)")
    p.add_argument("--record", type=Path, help="결과를 적을 새 파일(이미 있으면 덮어쓰지 않는다)")
    a = p.parse_args(argv)
    lab = (a.lab or (PERSONAL if PERSONAL.is_file() else SHARED)).resolve()
    if not lab.is_file():
        p.error("--lab 파일이 없다")
    if a.record and a.record.exists():
        p.error("--record 파일이 이미 있다. 다른 이름을 쓴다")
    if a.record and not a.record.parent.is_dir():
        p.error("--record의 폴더가 없다. 폴더를 먼저 만든다")
    if importlib.util.find_spec("langgraph") is None:
        p.error("langgraph가 없는 Python이다. Starter Kit .venv를 활성화한다")
    print("점검 파일:", target(lab))
    rows = run_checks(lab)
    for step, verdict, message in rows:
        print(f"{step:6} {verdict}  {message}")
    failures = sum(v == "FAIL" for _, v, _ in rows)
    print(f"자동 점검 {len(rows) - failures}/{len(rows)} PASS · 직접 기록할 항목: {', '.join(MANUAL)}")
    if a.record:
        with a.record.open("x", encoding="utf-8") as f:
            f.write(record_text(rows, lab))
    return 1 if failures else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
