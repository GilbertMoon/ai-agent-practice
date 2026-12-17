"""Chapter 05 실습 점검 실행기: 기본 실습 명령을 차례로 실행하고 강의안 PASS 기준과 비교한다.

외부 API·모델·DB를 쓰지 않는다. 실행기는 실습 파일을 고치지 않으며, --record로 지정한 새 파일만 쓴다.
사용법: python check_ch05.py [--lab <ch05_graph_lab.py 경로>] [--record <새 기록 파일.md>]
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
CH05 = ROOT / "book" / "lessons" / "advanced-rag" / "chapter05"
LEGACY, SHARED = CH05 / "lesson20_lab.py", CH05 / "ch05_graph_lab.py"
PERSONAL = Path.home() / "ch05-work" / "ch05_graph_lab.py"
# 사람이 직접 읽거나 답해야 해서 실행기가 판정하지 않는 항목
MANUAL = {"S01": "환경 확인", "S01-A": "실습 파일 만들기", "S05": "Node 코드 읽기", "S07": "compile과 invoke 구분",
          "S10": "원 질문 보존", "D1": "전략 선택", "S16": "Starter Kit 회귀(강의안 STEP 16 명령)"}
TRACING = ("LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING", "LANGCHAIN_TRACING")
BASE_ROWS = {"Q01", "Q03", "Q04", "Q05", "Q06", "F1", "F2", "F3", "F4", "I01", "I02", "I03", "I04", "I05"}
BASE_MUTANTS = {"no_citation_guard", "no_skip_after_error", "model_on_insufficient", "no_version_filter",
                "trace_overwrite", "index_no_verify"}       # tie_order는 과제 4에서 다루므로 어느 결과든 받는다


def run(*args):
    """자식 Python으로 실행한다. 자동 추적은 끄고 출력은 UTF-8로 고정한다. 모든 점검이 이 함수를 거친다."""
    env = {**os.environ, **dict.fromkeys(TRACING, "false"), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=CH05, env=env, timeout=120)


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


def statuses(trace):
    return [t["status"] for t in trace]


def s02(lab):
    need(ok_json(run(LEGACY, "compare"))["equal"] is True, "equal이 true가 아니다")
    return "직접 실행과 Graph 결과가 같다"


def s03(lab):
    base = ok_json(run(LEGACY, "state"))
    need(set(base["input"]) == {"question", "k", "fault", "trace"}, f"입력 키 {sorted(base['input'])}")
    need({"search_question", "hits", "answer", "sources", "abstained", "status", "trace"} <= set(base["output"]),
         "기본 예제의 출력 키가 모자란다")
    out = ok_json(run(lab, "state"))
    need({"draft", "selected", "question", "k", "fault"} <= set(out["not_in_output"]), f"{out['not_in_output']}")
    need(out["state_bytes"] > out["output_bytes"] > 0, "State가 출력보다 크지 않다")
    return f"출력에 없는 필드 {len(out['not_in_output'])}개, State {out['state_bytes']} / 출력 {out['output_bytes']}바이트"


def s04(lab):
    got = ok_json(run(LEGACY, "reducer"))
    need(got == {"value": "B", "events": ["A", "B"]}, f"기본 예제 {got}")
    got = ok_json(run(lab, "reducer"))
    need(got == {"with_reducer": {"value": "B", "events": ["A", "B"]}, "no_reducer": {"value": "B", "events": ["B"]}}, f"{got}")
    return "Reducer 있음 [A, B], 없음 [B]"


def s06(lab):
    query = ("retrieve", "generate", "validate")
    for args, nodes in (((LEGACY, "diagram"), query), ((lab, "diagram"), query),
                        ((lab, "diagram", "--graph", "indexing"), ("check_file", "load", "split", "embed", "store", "verify"))):
        lines = [line.strip() for line in exited(run(*args)).stdout.splitlines()]
        got = sorted(line for line in lines if "-->" in line or "-.->" in line or "-. " in line)
        want = sorted(f"{a} --> {b};" for a, b in zip(("__start__", *nodes), (*nodes, "__end__")))
        need(got == want, f"Edge가 다르다 {sorted(set(got) ^ set(want))}")
    return "세 그래프의 그림에 나온 Edge가 모두 고정 직선이다"


def s08(lab):
    codes = [run(LEGACY, "ask", "--question", " ").returncode, run(lab, "ask", "--question", " ").returncode]
    need(codes == [2, 2], f"종료 코드 {codes}")
    exited(run(LEGACY, "ask", "--question", "안전대 실제 수량"))
    return "빈 질문은 두 파일 모두 종료 코드 2, 정상 질문은 0"


def s08a(lab):
    want = {"none": "ACTIVE", "duplicate": "SKIPPED", "parse": "ERROR", "embed": "ERROR", "verify": "FAILED"}
    marks = {"none": "OK OK OK OK OK OK", "duplicate": "REJECTED SKIPPED SKIPPED SKIPPED SKIPPED SKIPPED",
             "parse": "OK ERROR SKIPPED SKIPPED SKIPPED SKIPPED", "embed": "OK OK OK ERROR SKIPPED SKIPPED",
             "verify": "OK OK OK OK OK REJECTED"}
    outs = {fault: ok_json(run(lab, "index", "--fault", fault)) for fault in want}
    got = {fault: out["status"] for fault, out in outs.items()}
    need(got == want, f"{got}")
    saved = {"none": (3, None), "duplicate": (3, "DUPLICATE"), "parse": (0, "ValueError"), "embed": (0, "TimeoutError"),
             "verify": (3, "VERIFY_FAILED")}
    for fault, out in outs.items():
        need((out["stored_rows"], out["code"]) == saved[fault], f"{fault}: stored={out['stored_rows']} code={out['code']}")
        need(" ".join(t.split(":")[1] for t in out["trace"]) == marks[fault], f"{fault}: {out['trace']}")
        need(out["active"] == (fault in ("none", "duplicate")), f"{fault}: active={out['active']}")
    return "적재 5경우: " + " / ".join(got.values())


def s09(lab):
    out = ok_json(run(LEGACY, "ask"))
    need(out["hits"] and len(out["sources"]) < len(out["hits"]), "후보와 인용이 구분되지 않는다")
    need(out["hits"][0]["document_id"] == "FALL-01", f"1위 후보가 {out['hits'][0]['document_id']}")
    return f"후보 {len(out['hits'])}개, 인용 {len(out['sources'])}개"


def s11(lab):
    q = "안전대 실제 수량과 관리 절차"
    wide, narrow = (ok_json(run(LEGACY, "ask", "--question", q, "--k", k)) for k in ("3", "1"))
    need((len(wide["sources"]), narrow["abstained"]) == (2, True), "복합 질문 결과가 다르다")
    need(statuses(narrow["trace"]) == ["OK"] * 3, "보류한 실행의 trace가 모두 OK가 아니다")
    return "복합 질문: k=3 인용 2개, k=1 보류"


def s12(lab):
    for question in ("날씨", "안전대 수량", "안전대 실제 수량이 아닌 필요 수량 10개", "안전대 실제 수량?"):
        need(ok_json(run(LEGACY, "ask", "--question", question))["status"] == "ABSTAINED", f"{question}: 보류하지 않았다")
    return "지원하지 않는 질문 4개 모두 보류"


def s12a(lab):
    out = ok_json(run(lab, "ask", "--question", "A동 안전대 보유 수량"))
    need((out["status"], out["answer"], out["sources"], out["model_calls"]) == ("COMPLETED", "8개", ["FALL-01"], 1), "정상 질문 결과가 다르다")
    out = ok_json(run(lab, "ask", "--question", "A동 안전대 수량", "--k", "1"))
    need((out["status"], out["evidence_status"], out["hits"]) == ("COMPLETED", "SUFFICIENT", ["FALL-01"]), "k=1 결과가 다르다")
    cases = {"B동 소화기 수량": "VALUE_NOT_FOUND", "C동 크레인 정격 하중": "NO_EVIDENCE", "A동 안전대 수량": "AMBIGUOUS"}
    for question, want in cases.items():
        out = ok_json(run(lab, "ask", "--question", question))
        need((out["evidence_status"], out["model_calls"]) == (want, 0), f"{question}: {out['evidence_status']}")
    out = ok_json(run(lab, "ask", "--fault", "citation"))
    need((out["code"], out["sources"]) == ("CITATION_NOT_ALLOWED", []), "조작한 인용이 통과했다")
    return "정상 1종, 보류 3종 모델 0회, 조작한 인용 거부, k=1은 답함"


def s13(lab):
    order = [name for chunk in ok_json(run(LEGACY, "stream")) for name in chunk]
    need(order == ["retrieve", "generate", "validate"], f"{order}")
    return " → ".join(order)


def s14(lab):
    want = {"retrieve": ["ERROR", "SKIPPED", "SKIPPED"], "generate": ["OK", "ERROR", "SKIPPED"],
            "citation": ["OK", "OK", "REJECTED"]}
    final = {"retrieve": ("ERROR", "RETRIEVAL_FAILED", 0), "generate": ("ERROR", "GENERATION_FAILED", 0),
             "citation": ("ABSTAINED", "EVIDENCE_MISMATCH", 0)}
    for fault in want:
        out = ok_json(run(LEGACY, "ask", "--fault", fault))
        need(statuses(out["trace"]) == want[fault], f"{fault}: {out['trace']}")
        need((out["status"], out["error_code"], len(out["sources"])) == final[fault], f"{fault}: {out['status']} {out['error_code']}")
    return "실패 3종의 상태·사유·trace가 강의안과 같다"


def s14a(lab):
    chunks = {name: keys for chunk in ok_json(run(lab, "stream", "--fault", "retrieve")) for name, keys in chunk.items()}
    want = {"retrieve": ["abstained", "answer", "code", "sources", "status", "trace"], "generate": ["trace"], "validate": ["trace"]}
    need(chunks == want, f"stream {chunks}")
    p = run(lab, "matrix")
    rows, out = json_lines(p)
    missing = BASE_ROWS - {r["id"] for r in rows}
    need(not missing, f"기본 행이 없다 {sorted(missing)}")
    need(p.returncode == 0 and out["passed"] == out["total"], f"{out['passed']}/{out['total']}")
    return f"{out['passed']}/{out['total']} PASS, 실패 뒤 Node는 trace만 갱신"


def s15(lab):
    columns = ("equivalent", "answer_correct", "evidence_ids_correct", "abstention_correct")
    rows = ok_json(run(LEGACY, "evaluate"))["rows"]
    need(len(rows) == 5 and all(r[c] is True for r in rows for c in columns), "평가 5행이 모두 True가 아니다")
    p = run("-m", "unittest", "test_lesson20_lab")
    ran = re.search(r"Ran (\d+) tests", p.stderr)
    need(p.returncode == 0 and ran and ran[1] == "14", "자동 테스트 14개가 통과하지 않았다")
    return "평가 5행의 네 열 모두 True, 자동 테스트 14개 통과"


def s15a(lab):
    p = exited(run(lab, "compare", "--repeat", "1"))
    out = json.loads(p.stdout[p.stdout.rindex("\n{\n") + 1:])
    need(out["equal"] == out["total"] >= 18, f"{out['equal']}/{out['total']}")
    want = {"retrieve": ("exception InjectedFault: RETRIEVE_FAILED", "ERROR", "RETRIEVE_FAILED"),
            "generate": ("exception InjectedFault: GENERATE_FAILED", "ERROR", "GENERATE_FAILED"),
            "citation": ("returned ABSTAINED code=CITATION_NOT_ALLOWED", "ABSTAINED", "CITATION_NOT_ALLOWED")}
    for fault, expected in want.items():
        r = ok_json(run(lab, "compare", "--fault", fault))
        need((r["direct"], r["graph_status"], r["graph_code"]) == expected, f"{fault}: {r['direct']} / {r['graph_status']}")
    return f"{out['equal']}/{out['total']} 동등, 실패 3종의 정해 둔 차이 확인"


def s15b(lab):
    rows, out = json_lines(exited(run(lab, "mutate")))
    killed = {r["mutant"] for r in rows if r["result"] == "KILLED"}
    need(BASE_MUTANTS <= killed, f"잡지 못한 기본 변이 {sorted(BASE_MUTANTS - killed)}")
    return f"변이 {out['killed']}/{out['total']} 검출"


CHECKS = {"S02": s02, "S03": s03, "S04": s04, "S06": s06, "S08": s08, "S08-A": s08a, "S09": s09, "S11": s11,
          "S12": s12, "S12-A": s12a, "S13": s13, "S14": s14, "S14-A": s14a, "S15": s15, "S15-A": s15a, "S15-B": s15b}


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
        return "공개 사본 ch05_graph_lab.py" + ("" if PERSONAL.is_file() else " (개인 파일이 없어 공개 사본을 점검함)")
    return "개인 파일 " + lab.name


def record_text(rows, lab):
    lines = ["# Chapter 05 실습 점검 기록", "",
             f"- 점검 파일: {target(lab)}, SHA-256 앞 12자리 `{hashlib.sha256(lab.read_bytes()).hexdigest()[:12]}`",
             f"- 실행 일시: {datetime.now().astimezone():%Y-%m-%d %H:%M %z}",
             f"- Python {sys.version.split()[0]}, langgraph {importlib.metadata.version('langgraph')}", "",
             "| ID | 판정 | 실제 결과 |", "|---|---|---|"]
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
