"""Chapter 05 LangGraph 고정 Workflow 실습 (교육용 독립 예제).

표준 라이브러리 + langgraph만 쓴다. 외부 호출 0, 실제 모델 호출 0, DB 0.
모든 문서와 수치는 가상 현장의 교육용 합성 데이터다. 교수자 Reference를 단순화했으며 같은 코드가 아니다.
'답변 모델'은 근거 문장에서 값을 꺼내는 규칙 함수다(실제 LLM이 아니다). model_calls는 그 함수를 부른 횟수다.
"""
import argparse
import json
import operator
import re
import statistics
import sys
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

# ---- 합성 문서 [학생 변경 가능] -------------------------------------------------------------
DOCS = [
    {"id": "FALL-01", "version": 2, "active": True, "text": "A동 안전대 실제 보유 수량은 8개이다."},
    {"id": "FALL-02", "version": 2, "active": True, "text": "A동 안전대 필요 수량은 10개이다."},
    {"id": "LADDER-01", "version": 3, "active": True, "text": "A동 사다리 점검 주기는 30일이다."},
    {"id": "LADDER-00", "version": 2, "active": False, "text": "A동 사다리 점검 주기는 60일이다."},
    {"id": "FIRE-01", "version": 1, "active": True, "text": "B동 소화기 수량은 관리대장에 따른다."},
    {"id": "EDU-01", "version": 1, "active": True, "text": "A동 작업 전 안전 교육은 매일 실시한다."},
]
# 질문 [학생 변경 가능]: (id, 질문, 기대 근거 상태, 기대 답, 기대 인용)
QUESTIONS = [
    ("Q01", "A동 안전대 보유 수량", "SUFFICIENT", "8개", ["FALL-01"]),
    ("Q02", "A동 안전대 필요 수량", "SUFFICIENT", "10개", ["FALL-02"]),
    ("Q03", "A동 사다리 점검 주기", "SUFFICIENT", "30일", ["LADDER-01"]),
    ("Q04", "B동 소화기 수량", "VALUE_NOT_FOUND", None, []),
    ("Q05", "C동 크레인 정격 하중", "NO_EVIDENCE", None, []),
    ("Q06", "A동 안전대 수량", "AMBIGUOUS", None, []),
]
VALUE = re.compile(r"\d+(?:개|일|명|kg|m)")
ABSTAIN = "근거 부족으로 답변 보류"
REJECT = "근거 검증 실패로 보류"
ERROR_ANSWER = "실행 오류로 답변 보류"
FAULTS = ("none", "retrieve", "generate", "citation")
MUTANT = set()   # 변이 시험이 켜는 이름. 평소에는 비어 있다(mutate 명령만 사용)


class InjectedFault(RuntimeError):
    """실패 주입으로 일으킨 예외."""


# ---- 직접 실행과 그래프가 함께 쓰는 처리 함수 -------------------------------------------------
def retrieve_fn(question, k, fault="none"):
    """검색 전 필터(활성 판만) → 낱말 겹침 점수 → 상위 k개 후보."""
    if fault == "retrieve":
        raise InjectedFault("RETRIEVE_FAILED")
    terms = question.split()
    pool = DOCS if "no_version_filter" in MUTANT else [d for d in DOCS if d["active"]]
    scored = [(sum(t in d["text"] for t in terms), d["id"]) for d in pool]
    key = (lambda x: -x[0]) if "tie_order" in MUTANT else (lambda x: (-x[0], x[1]))
    return [doc_id for score, doc_id in sorted(scored, key=key) if score > 0][:k]


def text_of(doc_id):
    return next(d["text"] for d in DOCS if d["id"] == doc_id)


def check_evidence(question, hits):
    """근거 충분성: 질문 낱말을 모두 덮는 후보만 근거로 본다. 값이 없거나 값이 둘 이상이면 보류."""
    terms = question.split()
    covering = [h for h in hits if all(t in text_of(h) for t in terms)]
    if not covering:
        return "NO_EVIDENCE", []
    values = {h: VALUE.search(text_of(h)) for h in covering}
    with_value = [h for h in covering if values[h]]
    if not with_value:
        return "VALUE_NOT_FOUND", []
    if len({values[h].group() for h in with_value}) > 1:
        return "AMBIGUOUS", []
    return "SUFFICIENT", with_value[:1]


def answer_model(question, selected, fault="none"):
    """규칙 '답변 모델'(실제 LLM 아님): 선택 근거에서 값과 인용을 만든다."""
    if fault == "generate":
        raise InjectedFault("GENERATE_FAILED")
    return {"answer": VALUE.search(text_of(selected[0])).group(), "sources": list(selected)}


def generate_fn(question, evidence_status, selected, fault="none"):
    """근거가 충분할 때만 모델을 부른다. 반환: (초안, 모델 호출 수)."""
    if evidence_status != "SUFFICIENT" and "model_on_insufficient" not in MUTANT:
        return {"answer": ABSTAIN, "sources": [], "abstained": True}, 0
    if evidence_status != "SUFFICIENT":          # 변이: 근거가 없어도 모델을 부른다
        return {"answer": ABSTAIN, "sources": [], "abstained": True}, 1
    draft = answer_model(question, selected, fault)
    if fault == "citation":
        draft["sources"] = draft["sources"] + ["FAKE-99"]   # 생성 직후 인용 조작
    return {**draft, "abstained": False}, 1


def citation_guard(draft, selected):
    """Citation Guard: 인용은 선택 근거 안에 있어야 하고, 답의 값이 인용 문서에 있어야 한다."""
    if draft["abstained"] or "no_citation_guard" in MUTANT:
        return "OK", None
    if not draft["sources"] or any(s not in selected for s in draft["sources"]):
        return "REJECTED", "CITATION_NOT_ALLOWED"
    if any(draft["answer"] not in text_of(s) for s in draft["sources"]):
        return "REJECTED", "VALUE_NOT_IN_SOURCE"
    return "OK", None


def validate_input(question, k, fault):
    """실행 경계의 입력 검증(TypedDict는 실행 중 타입을 검사하지 않는다)."""
    if not isinstance(question, str) or not question.strip() or len(question) > 200:
        raise ValueError("QUESTION_INVALID")
    if not isinstance(k, int) or not 1 <= k <= 3:
        raise ValueError("K_OUT_OF_RANGE")
    if fault not in FAULTS:
        raise ValueError("FAULT_NOT_SUPPORTED")


def run_direct(question, k=3, fault="none"):
    """기존 방식: 함수를 차례로 부른다. 예외는 호출자에게 그대로 전파된다."""
    validate_input(question, k, fault)
    hits = retrieve_fn(question, k, fault)
    status, selected = check_evidence(question, hits)
    draft, calls = generate_fn(question, status, selected, fault)
    verdict, code = citation_guard(draft, selected)
    if verdict == "REJECTED":
        draft = {"answer": REJECT, "sources": [], "abstained": True}
    return {"status": "ABSTAINED" if draft["abstained"] else "COMPLETED", "answer": draft["answer"],
            "sources": draft["sources"], "abstained": draft["abstained"], "hits": hits,
            "evidence_status": status, "model_calls": calls, "code": code}


# ---- Query Graph: State · Node · Edge ------------------------------------------------------
class QueryState(TypedDict, total=False):
    question: str            # 입력(Node가 바꾸지 않는다)
    k: int
    fault: str
    hits: list               # retrieve가 덮어쓴다
    evidence_status: str
    selected: list           # 내부 필드: 근거로 고른 문서 id
    draft: dict              # 내부 필드: 검증 전 답
    answer: str
    sources: list
    abstained: bool
    status: str
    code: str
    model_calls: int
    trace: Annotated[list, operator.add]   # Reducer: Node마다 덧붙인다(덮어쓰지 않는다)


class OverwriteState(QueryState, total=False):
    trace: list              # 변이 trace_overwrite용: Reducer 없음 → 마지막 Node 값만 남는다


def failed(node, exc):
    code = str(exc) if isinstance(exc, InjectedFault) else type(exc).__name__
    return {"status": "ERROR", "code": code, "answer": ERROR_ANSWER, "sources": [], "abstained": True,
            "trace": [node + ":ERROR"]}


def guarded(node, fn):
    """앞 Node가 ERROR면 업무를 하지 않고 SKIPPED만 기록한다(고정 Edge는 그대로 다음 Node로 간다)."""
    def wrapper(s):
        if s.get("status") == "ERROR" and "no_skip_after_error" not in MUTANT:
            return {"trace": [node + ":SKIPPED"]}
        try:
            return fn(s)
        except Exception as exc:          # 예상 밖 예외도 ERROR 상태로 바꿔 그래프를 끝까지 진행
            return failed(node, exc)
    return wrapper


def retrieve(s):
    return {"hits": retrieve_fn(s["question"], s["k"], s["fault"]), "status": "RUNNING",
            "trace": ["retrieve:OK"]}


def generate(s):
    status, selected = check_evidence(s["question"], s.get("hits", []))
    try:
        draft, calls = generate_fn(s["question"], status, selected, s["fault"])
    except InjectedFault as exc:
        return {**failed("generate", exc), "evidence_status": status, "model_calls": 1}  # 시도도 1회로 센다
    return {"evidence_status": status, "selected": selected, "draft": draft, "model_calls": calls,
            "trace": ["generate:OK"]}


def validate(s):
    verdict, code = citation_guard(s["draft"], s["selected"])
    if verdict == "REJECTED":
        return {"status": "ABSTAINED", "answer": REJECT, "sources": [], "abstained": True, "code": code,
                "trace": ["validate:REJECTED"]}
    d = s["draft"]
    return {"status": "ABSTAINED" if d["abstained"] else "COMPLETED", "answer": d["answer"],
            "sources": d["sources"], "abstained": d["abstained"], "code": None, "trace": ["validate:OK"]}


QUERY_NODES = (("retrieve", retrieve), ("generate", generate), ("validate", validate))


def build_query_graph(state_cls=QueryState):
    g = StateGraph(state_cls)
    for name, fn in QUERY_NODES:
        g.add_node(name, guarded(name, fn))
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", "validate")
    g.add_edge("validate", END)
    return g.compile()


QUERY_GRAPH = build_query_graph()
OUTPUT_KEYS = ("status", "answer", "sources", "abstained", "hits", "evidence_status", "model_calls", "code")


def initial(question, k=3, fault="none"):
    validate_input(question, k, fault)
    return {"question": question, "k": k, "fault": fault, "model_calls": 0, "code": None, "trace": []}


def run_graph_state(question, k=3, fault="none"):
    graph = build_query_graph(OverwriteState) if "trace_overwrite" in MUTANT else QUERY_GRAPH
    return graph.invoke(initial(question, k, fault), config={"recursion_limit": 10})


def run_graph(question, k=3, fault="none"):
    s = run_graph_state(question, k, fault)
    return {**{key: s.get(key) for key in OUTPUT_KEYS}, "trace": s["trace"]}


# ---- Indexing Graph ------------------------------------------------------------------------
FILE = {"name": "safety_guide_v1.pdf", "sha256": "synthetic-sha-001",
        "pages": ["A동 안전대 실제 보유 수량은 8개이다. A동 안전대 필요 수량은 10개이다.",
                  "A동 사다리 점검 주기는 30일이다."]}
INDEX_FAULTS = ("none", "duplicate", "parse", "embed", "verify")


class IndexState(TypedDict, total=False):
    fault: str
    pages: list
    chunks: list
    vectors: list
    stored: int
    status: str
    code: str
    trace: Annotated[list, operator.add]


def index_guard(node, fn):
    """앞 Node가 업무 거부(status FAILED·SKIPPED)나 ERROR로 끝났으면 SKIPPED. 예상 밖 예외는 ERROR."""
    def wrapper(s):
        if s.get("status") in ("SKIPPED", "FAILED", "ERROR"):
            return {"trace": [node + ":SKIPPED"]}
        try:
            return fn(s)
        except Exception as exc:
            return {"status": "ERROR", "code": type(exc).__name__, "trace": [node + ":ERROR"]}
    return wrapper


def make_index_graph(store):
    """store: {sha256: {"rows": [...], "active": bool}}. 실행이 끝나도 남는 메모리 dict(실제 DB 아님)."""
    def check_file(s):
        if FILE["sha256"] in store:
            return {"status": "SKIPPED", "code": "DUPLICATE", "trace": ["check_file:REJECTED"]}
        return {"status": "RUNNING", "trace": ["check_file:OK"]}

    def load(s):
        if s["fault"] == "parse":
            raise ValueError("synthetic parser failure")
        return {"pages": list(FILE["pages"]), "trace": ["load:OK"]}

    def split(s):
        chunks = [sentence.strip() + "." for page in s["pages"] for sentence in page.split(".") if sentence.strip()]
        return {"chunks": chunks, "trace": ["split:OK"]}

    def embed(s):
        if s["fault"] == "embed":
            raise TimeoutError("synthetic embedding timeout")
        return {"vectors": [[len(c), c.count(" ")] for c in s["chunks"]], "trace": ["embed:OK"]}

    def store_rows(s):
        store[FILE["sha256"]] = {"rows": list(zip(s["chunks"], s["vectors"])), "active": False}
        return {"stored": len(s["chunks"]), "trace": ["store:OK"]}

    def verify(s):
        recount = len(store[FILE["sha256"]]["rows"]) - (1 if s["fault"] == "verify" else 0)
        if recount != s["stored"] and "index_no_verify" not in MUTANT:
            return {"status": "FAILED", "code": "VERIFY_FAILED", "trace": ["verify:REJECTED"]}
        store[FILE["sha256"]]["active"] = True
        return {"status": "ACTIVE", "trace": ["verify:OK"]}

    nodes = [("check_file", check_file), ("load", load), ("split", split), ("embed", embed),
             ("store", store_rows), ("verify", verify)]
    g = StateGraph(IndexState)
    for name, fn in nodes:
        g.add_node(name, index_guard(name, fn))
    g.add_edge(START, nodes[0][0])
    for (a, _), (b, _) in zip(nodes, nodes[1:]):
        g.add_edge(a, b)
    g.add_edge(nodes[-1][0], END)
    return g.compile()


def run_index(fault="none", store=None):
    if fault not in INDEX_FAULTS:
        raise ValueError("FAULT_NOT_SUPPORTED")
    store = {} if store is None else store
    if fault == "duplicate":                     # 같은 파일을 한 번 먼저 적재해 둔다
        make_index_graph(store).invoke({"fault": "none", "trace": []})
    s = make_index_graph(store).invoke({"fault": fault, "trace": []}, config={"recursion_limit": 10})
    doc = store.get(FILE["sha256"])
    return {"status": s["status"], "code": s.get("code"), "trace": s["trace"],
            "stored_rows": len(doc["rows"]) if doc else 0, "active": bool(doc and doc["active"])}


# ---- 실패 주입 매트릭스 [학생 변경 가능: 행 추가] -----------------------------------------------
# (id, 종류, 입력, 기대). 기대에 적은 키만 비교한다. not_in_hits는 '후보에 없어야 하는 문서'다.
MATRIX = [
    ("Q01", "query", ("A동 안전대 보유 수량", 3, "none"),
     {"status": "COMPLETED", "answer": "8개", "sources": ["FALL-01"], "model_calls": 1,
      "trace": ["retrieve:OK", "generate:OK", "validate:OK"]}),
    ("Q03", "query", ("A동 사다리 점검 주기", 3, "none"),
     {"status": "COMPLETED", "answer": "30일", "not_in_hits": ["LADDER-00"]}),   # 이전 판은 후보에도 없다
    ("Q04", "query", ("B동 소화기 수량", 3, "none"),
     {"status": "ABSTAINED", "evidence_status": "VALUE_NOT_FOUND", "model_calls": 0}),
    ("Q05", "query", ("C동 크레인 정격 하중", 3, "none"),
     {"status": "ABSTAINED", "evidence_status": "NO_EVIDENCE", "model_calls": 0, "sources": []}),
    ("Q06", "query", ("A동 안전대 수량", 3, "none"),
     {"status": "ABSTAINED", "evidence_status": "AMBIGUOUS", "model_calls": 0}),
    ("F1", "query", ("A동 안전대 보유 수량", 3, "retrieve"),
     {"status": "ERROR", "code": "RETRIEVE_FAILED", "model_calls": 0,
      "trace": ["retrieve:ERROR", "generate:SKIPPED", "validate:SKIPPED"]}),
    ("F2", "query", ("A동 안전대 보유 수량", 3, "generate"),
     {"status": "ERROR", "code": "GENERATE_FAILED", "model_calls": 1,
      "trace": ["retrieve:OK", "generate:ERROR", "validate:SKIPPED"]}),
    ("F3", "query", ("A동 안전대 보유 수량", 3, "citation"),
     {"status": "ABSTAINED", "code": "CITATION_NOT_ALLOWED", "sources": [],
      "trace": ["retrieve:OK", "generate:OK", "validate:REJECTED"]}),
    ("F4", "query", ("C동 크레인 정격 하중", 3, "citation"),
     {"status": "ABSTAINED", "code": None, "model_calls": 0,
      "trace": ["retrieve:OK", "generate:OK", "validate:OK"]}),
    ("I01", "index", ("none",), {"status": "ACTIVE", "stored_rows": 3, "active": True}),
    ("I02", "index", ("duplicate",),
     {"status": "SKIPPED", "code": "DUPLICATE",
      "trace": ["check_file:REJECTED", "load:SKIPPED", "split:SKIPPED", "embed:SKIPPED", "store:SKIPPED",
                "verify:SKIPPED"]}),
    ("I03", "index", ("parse",), {"status": "ERROR", "code": "ValueError", "stored_rows": 0}),
    ("I04", "index", ("embed",),
     {"status": "ERROR", "code": "TimeoutError", "stored_rows": 0,
      "trace": ["check_file:OK", "load:OK", "split:OK", "embed:ERROR", "store:SKIPPED", "verify:SKIPPED"]}),
    ("I05", "index", ("verify",), {"status": "FAILED", "code": "VERIFY_FAILED", "active": False}),
]


def matrix_rows():
    rows = []
    for row_id, kind, args, expected in MATRIX:
        got = run_graph(*args) if kind == "query" else run_index(*args)
        diff = sorted(key for key, value in expected.items()
                      if (any(h in got.get("hits", []) for h in value) if key == "not_in_hits" else got.get(key) != value))
        rows.append({"id": row_id, "status": got["status"], "trace": "/".join(t.split(":")[1] for t in got["trace"]),
                     "result": "PASS" if not diff else "FAIL", "diff": diff})
    return rows


def compare_rows():
    """질문 6개 × k 1~3 = 18건. 출력 8키(trace 제외)를 직접 실행과 비교한다."""
    rows = []
    for k in (1, 2, 3):
        for qid, question, *_ in QUESTIONS:
            direct = run_direct(question, k)
            graph = run_graph(question, k)
            diff = [key for key in OUTPUT_KEYS if direct[key] != graph[key]]
            rows.append({"id": qid, "k": k, "equal": not diff, "diff": diff, "status": graph["status"],
                         "evidence_status": graph["evidence_status"]})
    return rows


def timing(repeat):
    """같은 질문을 번갈아 실행한 시간(ms, 이 기계의 FIXTURE 측정. 실제 모델 지연이 아니다)."""
    direct, graph = [], []
    for _ in range(repeat):
        for _, question, *_ in QUESTIONS:
            t0 = time.perf_counter(); run_direct(question); t1 = time.perf_counter()
            run_graph(question); t2 = time.perf_counter()
            direct.append((t1 - t0) * 1000); graph.append((t2 - t1) * 1000)
    return {"runs_per_path": len(direct), "direct_median_ms": round(statistics.median(direct), 3),
            "graph_median_ms": round(statistics.median(graph), 3)}


MUTANTS = {
    "no_citation_guard": "validate가 인용을 검사하지 않는다",
    "no_skip_after_error": "앞 Node가 ERROR여도 다음 Node가 업무를 한다",
    "model_on_insufficient": "근거가 부족해도 모델을 부른다",
    "no_version_filter": "검색 전 활성 판 필터를 뺀다",
    "trace_overwrite": "trace Reducer를 빼서 덮어쓰기로 바꾼다",
    "index_no_verify": "저장 뒤 재계수가 달라도 ACTIVE로 만든다",
    "tie_order": "같은 점수일 때 문서 id 순서 규칙을 뺀다",
}


def mutate():
    out = []
    for name, description in MUTANTS.items():
        MUTANT.clear(); MUTANT.add(name)
        try:
            failed_rows = [r["id"] for r in matrix_rows() if r["result"] == "FAIL"]
        except Exception as exc:                  # 변이가 실행 자체를 깨도 '검출'로 본다
            failed_rows = ["crash:" + type(exc).__name__]
        finally:
            MUTANT.clear()
        out.append({"mutant": name, "description": description,
                    "result": "KILLED" if failed_rows else "SURVIVED", "failed_rows": failed_rows})
    return out


def repeat_count(text):
    value = int(text) if text.isdigit() else 0
    if not 1 <= value <= 200:
        raise argparse.ArgumentTypeError("1..200")
    return value


def main(argv=None):
    p = argparse.ArgumentParser(prog="ch05_graph_lab.py")
    p.add_argument("action", choices=["state", "reducer", "diagram", "ask", "stream", "compare", "index",
                                      "matrix", "mutate"])
    p.add_argument("--question", default="A동 안전대 보유 수량")
    p.add_argument("--k", type=int, choices=[1, 2, 3], default=3)
    p.add_argument("--fault", default="none")
    p.add_argument("--graph", choices=["query", "indexing"], default="query")
    p.add_argument("--repeat", type=repeat_count, default=20, help="1..200")
    a = p.parse_args(argv)
    try:
        if a.action == "diagram":
            g = QUERY_GRAPH if a.graph == "query" else make_index_graph({})
            print(g.get_graph().draw_mermaid())
            return 0
        if a.action == "ask":
            out = run_graph(a.question, a.k, a.fault)
        elif a.action == "state":
            s = run_graph_state(a.question, a.k, a.fault)
            size = lambda d: len(json.dumps(d, ensure_ascii=False).encode("utf-8"))
            out = {"input": initial(a.question, a.k, a.fault), "final_state_keys": sorted(s),
                   "not_in_output": sorted(set(s) - set(OUTPUT_KEYS) - {"trace"}),
                   "state_bytes": size(s), "output_bytes": size(run_graph(a.question, a.k, a.fault))}
        elif a.action == "reducer":
            class WithReducer(TypedDict, total=False):
                value: str
                events: Annotated[list, operator.add]

            class NoReducer(TypedDict, total=False):
                value: str
                events: list
            out = {}
            for label, cls in (("with_reducer", WithReducer), ("no_reducer", NoReducer)):
                g = StateGraph(cls)
                g.add_node("a", lambda s: {"value": "A", "events": ["A"]})
                g.add_node("b", lambda s: {"value": "B", "events": ["B"]})
                g.add_edge(START, "a"); g.add_edge("a", "b"); g.add_edge("b", END)
                out[label] = g.compile().invoke({"events": []})
        elif a.action == "stream":
            out = [{node: sorted(update)} for chunk in QUERY_GRAPH.stream(
                initial(a.question, a.k, a.fault), config={"recursion_limit": 10}, stream_mode="updates")
                for node, update in chunk.items()]
        elif a.action == "compare":
            if a.fault != "none":
                graph = run_graph(a.question, a.k, a.fault)
                try:
                    d = run_direct(a.question, a.k, a.fault)
                    direct = "returned " + d["status"] + " code=" + str(d["code"])
                except InjectedFault as exc:
                    direct = "exception " + type(exc).__name__ + ": " + str(exc)
                out = {"fault": a.fault, "direct": direct, "graph_status": graph["status"],
                       "graph_code": graph["code"], "graph_trace": graph["trace"]}
            else:
                rows = compare_rows()
                for r in rows:
                    print(json.dumps(r, ensure_ascii=False))
                out = {"equal": sum(r["equal"] for r in rows), "total": len(rows), "timing": timing(a.repeat)}
        elif a.action == "index":
            out = run_index(a.fault)
        elif a.action == "matrix":
            rows = matrix_rows()
            for r in rows:
                print(json.dumps(r, ensure_ascii=False))
            passed = sum(r["result"] == "PASS" for r in rows)
            print(json.dumps({"passed": passed, "total": len(rows)}))
            return 0 if passed == len(rows) else 1
        else:
            rows = mutate()
            for r in rows:
                print(json.dumps(r, ensure_ascii=False))
            print(json.dumps({"killed": sum(r["result"] == "KILLED" for r in rows), "total": len(rows)}))
            return 0
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
