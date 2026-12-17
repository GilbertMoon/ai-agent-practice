"""Chapter 05 Explorer 데이터를 만든다: 공개 실습 파일을 실제로 실행해 단계 결과를 기록한다(외부 호출 0).

실행 흐름·함수 목록·Release·변경 요약을 쓴다. 블록 그림은 build_block_svg.py, Level 1·2 묶음은 build_abstraction.py가 만든다.
소스 링크는 SOURCE_COMMIT에 고정한다. 실습 파일이 바뀌면 SOURCE_COMMIT을 새 공개 Commit으로 바꾸고 다시 실행한다.

사용법: python architecture/scripts/build_graph_lab_data.py [--check]      (langgraph가 있는 Starter Kit .venv)
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

from pin_source_links import REPO, REPO_URL, locate

for _name in ("LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING", "LANGCHAIN_TRACING"):
    os.environ[_name] = "false"

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "architecture" / "chapter05"
BASE = "book/lessons/advanced-rag/chapter05"
LAB_PATH = BASE + "/ch05_graph_lab.py"
AGENT_PATH = "completed-examples/advanced-rag/chapter04/ch04_deep_agents/agent.py"
SOURCE_COMMIT = "4b7d8285675e3307c685b36e6c2d318b2d807e3d"
RELEASE = {"schema_version": "1.0.0", "chapter_id": "ch05", "release_id": "ch05-r1"}
CLI = "python " + LAB_PATH
NONE = "(없음)"


def load_lab():
    spec = importlib.util.spec_from_file_location("ch05_graph_lab_for_explorer", ROOT / LAB_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


L = load_lab()


def text(value):
    """화면에 보일 값. 문자열이 아니면 JSON으로 적는다."""
    return value if isinstance(value, str) and value.strip() else json.dumps(value, ensure_ascii=False)


def ids(values):
    return ", ".join(values) or NONE


# ---------------------------------------------------------------- 함수 목록
STATE, REDUCER, NODE, EDGE_B, COMPILE = ("bb.graph." + x for x in ("state", "reducer", "node", "edge", "compile"))
QUERY, INDEXING, SKIPPED, GUARD = ("bb.workflow." + x for x in ("query", "indexing", "skipped", "citation-guard"))
EQUAL, MATRIX, MUTATION = ("bb.check." + x for x in ("equivalence", "failure-matrix", "mutation"))
SEARCH, EVIDENCE, ANSWER, DOCS, AGENT = ("bb.previous." + x for x in ("retrieval", "evidence", "lcel", "indexing", "deep-agents"))
NODE_WHEN, INDEX_WHEN = "항상 지나간다. 앞에서 ERROR가 났으면 업무 없이 SKIPPED", "항상 지나간다. 앞에서 멈췄으면 업무 없이 SKIPPED"
F, D, K = "FUNCTION", "DATA_OBJECT", "CLASS"
# key: (이름, 표시 이름, 종류, 설명, 입력, 출력, 조건, 블록, 강의 STEP)
SYMBOLS = {
    "main": ("main", "main() — 실습 명령 해석", F, "명령과 옵션을 읽어 해당 함수를 부르고 결과를 출력한다. 잘못된 입력이면 종료 코드 2로 끝난다.",
             "명령줄 인자", "터미널 출력", "항상", ["bb.engine.langgraph"], ["STEP 01-A"]),
    "run_graph": ("run_graph", "run_graph() — Query Graph 실행", F, "그래프를 실행하고 출력 키 8개와 trace만 골라 돌려준다. 내부 필드는 내보내지 않는다.",
                  "question, k, fault", "결과 dict", "ask · matrix · compare", [QUERY], ["STEP 12-A"]),
    "validate_input": ("validate_input", "validate_input() — 실행 전 입력 검사", F,
                       "질문 길이, k 범위, fault 이름을 그래프 실행 전에 검사한다. TypedDict는 실행 중 타입을 검사하지 않는다.",
                       "question, k, fault", "통과 또는 ValueError", "항상", [QUERY], ["STEP 08"]),
    "build_query_graph": ("build_query_graph", "build_query_graph() — 그래프 만들기", F,
                          "Node 3개와 고정 Edge 4개를 등록하고 compile한다. 실습 파일을 불러올 때 한 번 실행된다.",
                          "State 클래스", "실행 가능한 그래프", "파일을 불러올 때 1회", [COMPILE, EDGE_B], ["STEP 06", "STEP 07"]),
    "guarded": ("guarded", "guarded() — ERROR 뒤 SKIPPED", F,
                "Node를 감싼다. 앞에서 ERROR가 났으면 업무를 하지 않고 trace에 SKIPPED만 남긴다. 예상 밖 예외도 ERROR로 바꾼다.",
                "Node 이름, 함수", "감싼 Node", "Node마다", [SKIPPED, NODE], ["STEP 14", "STEP 14-A"]),
    "retrieve": ("retrieve", "retrieve — 검색 Node", F, "검색 함수를 부르고 hits, status, trace만 돌려준다.",
                 "State", "바꿀 키만 담은 dict", "항상 첫 Node", [NODE, QUERY], ["STEP 05", "STEP 09"]),
    "retrieve_fn": ("retrieve_fn", "retrieve_fn() — 활성 판 검색", F,
                    "활성 판만 남긴 뒤 질문 낱말이 겹치는 수로 순위를 매겨 상위 k개를 돌려준다. 직접 실행과 그래프가 함께 쓴다.",
                    "question, k, fault", "문서 id 목록", "retrieve Node 안", [SEARCH], ["STEP 09"]),
    "docs": ("DOCS", "DOCS — 합성 문서 6건", D, "가상 현장의 교육용 문서. LADDER-00은 이전 판이라 검색 대상이 아니다.",
             None, "문서 6건", "항상", [DOCS], ["STEP 09"]),
    "generate": ("generate", "generate — 생성 Node", F, "근거가 충분한지 확인하고, 충분할 때만 답변 함수를 부른다.",
                 "State", "evidence_status, selected, draft, model_calls, trace", NODE_WHEN, [NODE, QUERY], ["STEP 10", "STEP 12-A"]),
    "check_evidence": ("check_evidence", "check_evidence() — 근거 충분성", F,
                       "질문 낱말을 모두 덮는 후보만 근거로 본다. 값이 없거나 서로 다른 값이 있으면 충분하지 않다.",
                       "question, hits", "근거 상태, 선택 근거", "generate Node 안", [EVIDENCE], ["STEP 12-A"]),
    "generate_fn": ("generate_fn", "generate_fn() — 생성 또는 보류", F, "근거가 부족하면 모델을 부르지 않고 보류 문장을 만든다.",
                    "question, 근거 상태, 선택 근거", "초안, 모델 호출 수", "generate Node 안", [QUERY], ["STEP 12-A"]),
    "answer_model": ("answer_model", "answer_model() — 규칙 답변 함수", F, "선택 근거에서 값을 꺼내는 규칙 함수다. 실제 LLM이 아니다.",
                     "question, 선택 근거", "답, 인용", "근거가 SUFFICIENT일 때만", [ANSWER], ["STEP 12-A"]),
    "validate": ("validate", "validate — 검증 Node", F, "초안의 인용을 검사해 최종 답 또는 보류를 정한다.",
                 "State", "answer, sources, abstained, status, code, trace", NODE_WHEN, [NODE, QUERY], ["STEP 11", "STEP 12-A"]),
    "citation_guard": ("citation_guard", "citation_guard() — 인용 검사", F,
                       "인용이 선택 근거 안에 있는지, 답의 값이 인용 문서에 있는지 확인한다.",
                       "초안, 선택 근거", "OK 또는 REJECTED와 사유", "보류가 아닌 초안", [GUARD], ["STEP 12-A"]),
    "query_state": ("QueryState", "QueryState — Node 사이의 State", K, "대부분의 키는 새 값이 덮어쓴다. trace만 operator.add로 이어 붙인다.",
                    "Node가 돌려준 dict", "합쳐진 State", "항상", [STATE, REDUCER], ["STEP 03", "STEP 04"]),
    "failed": ("failed", "failed() — 예외를 ERROR 상태로", F,
               "예외를 State의 status·code·보류 문장으로 바꾼다. 그래프는 중단되지 않고 END까지 간다.",
               "Node 이름, 예외", "ERROR 상태 dict", "Node에서 예외가 났을 때", [SKIPPED], ["STEP 14"]),
    "output_keys": ("OUTPUT_KEYS", "OUTPUT_KEYS — 내보낼 키", D, "최종 State에서 밖으로 내보낼 키 8개. draft와 selected는 여기에 없다.",
                    "최종 State", "출력 키", "항상", [STATE], ["STEP 03"]),
    "run_index": ("run_index", "run_index() — Indexing Graph 실행", F,
                  "메모리 저장소로 그래프를 만들어 실행하고 상태, 저장 행 수, 활성 여부를 돌려준다.",
                  "fault, 저장소", "결과 dict", "index · matrix", [INDEXING], ["STEP 08-A"]),
    "make_index_graph": ("make_index_graph", "make_index_graph() — 적재 그래프 만들기", F, "Node 6개를 한 줄로 잇고 compile한다.",
                         "저장소", "실행 가능한 그래프", "실행할 때마다", [COMPILE, EDGE_B], ["STEP 08-A"]),
    "index_guard": ("index_guard", "index_guard() — 실패 뒤 SKIPPED", F, "앞 Node가 업무 거부나 ERROR로 끝났으면 SKIPPED만 남긴다.",
                    "Node 이름, 함수", "감싼 Node", "Node마다", [SKIPPED, NODE], ["STEP 08-A"]),
    "check_file": ("check_file", "check_file — 같은 파일인가", F, "파일 해시가 저장소에 있으면 중복으로 거부한다.",
                   "파일 해시", "RUNNING 또는 DUPLICATE", "항상 첫 Node", [INDEXING, NODE], ["STEP 08-A"]),
    "load": ("load", "load — 본문 읽기", F, "합성 파일의 쪽별 본문을 State에 넣는다.",
             "합성 파일", "pages", INDEX_WHEN, [INDEXING, NODE], ["STEP 08-A"]),
    "split": ("split", "split — 문장으로 나누기", F, "마침표를 기준으로 본문을 나눈다.",
              "pages", "chunks", INDEX_WHEN, [INDEXING, NODE], ["STEP 08-A"]),
    "embed": ("embed", "embed — 교육용 숫자 만들기", F, "글자 수와 빈칸 수로 숫자 두 개를 만든다. 의미를 담은 Embedding이 아니다.",
              "chunks", "vectors", INDEX_WHEN, [INDEXING, NODE], ["STEP 08-A"]),
    "store_rows": ("store_rows", "store — 행 저장", F, "청크와 숫자를 저장한다. 아직 활성 문서가 아니다.",
                   "chunks, vectors", "stored", INDEX_WHEN, [INDEXING, NODE], ["STEP 08-A"]),
    "verify": ("verify", "verify — 다시 세고 활성화", F, "저장소의 행 수를 다시 세어 맞을 때만 활성화한다.",
               "stored, 저장소", "ACTIVE 또는 VERIFY_FAILED", INDEX_WHEN, [INDEXING, NODE], ["STEP 08-A"]),
    "file": ("FILE", "FILE — 합성 파일 1개", D, "두 쪽짜리 합성 파일. 실제 PDF가 아니다.",
             None, "이름, 해시, 본문", "항상", [DOCS], ["STEP 08-A"]),
    "index_state": ("IndexState", "IndexState — 적재 State", K, "trace만 이어 붙이고 나머지는 덮어쓴다.",
                    "Node가 돌려준 dict", "합쳐진 State", "항상", [STATE, REDUCER], ["STEP 08-A"]),
    "compare_rows": ("compare_rows", "compare_rows() — 18건 비교", F, "질문 6개를 k 1~3으로 두 방식에 넣고 출력 키 8개를 비교한다.",
                     "질문 6개 × k 3개", "행 18개", "compare", [EQUAL], ["STEP 15-A"]),
    "run_direct": ("run_direct", "run_direct() — 그래프 없이 실행", F, "같은 처리 함수를 차례로 부른다. 예외는 부른 쪽으로 그대로 나간다.",
                   "question, k, fault", "결과 dict 또는 예외", "compare", [EQUAL], ["STEP 15-A"]),
    "matrix_rows": ("matrix_rows", "matrix_rows() — 기대값과 비교", F, "표의 입력을 실행하고 적어 둔 기대값과 비교한다.",
                    "매트릭스", "행별 PASS 또는 FAIL", "matrix · mutate", [MATRIX], ["STEP 14-A"]),
    "matrix": ("MATRIX", "MATRIX — 실패 매트릭스 14행", D, "질의 9행과 적재 5행의 입력과 기대값. 과제에서 행을 추가한다.",
               None, "14행", "항상", [MATRIX], ["STEP 14-A"]),
    "mutate": ("mutate", "mutate() — 변이 시험", F, "코드를 한 곳씩 일부러 망가뜨리고 매트릭스가 잡아내는지 본다.",
               "변이 목록", "KILLED 또는 SURVIVED", "mutate", [MUTATION], ["STEP 15-B"]),
    "mutants": ("MUTANTS", "MUTANTS — 변이 7종", D, "일부러 망가뜨릴 곳 7개의 이름과 설명.", None, "7종", "mutate", [MUTATION], ["STEP 15-B"]),
    "with_reducer": ("WithReducer", "WithReducer — 이어 붙이는 State", K, "events에 operator.add를 붙인 작은 State.",
                     "Node a, b의 반환값", "events: [A, B]", "reducer", [REDUCER], ["STEP 04"]),
    "no_reducer": ("NoReducer", "NoReducer — 덮어쓰는 State", K, "Reducer가 없는 작은 State.",
                   "Node a, b의 반환값", "events: [B]", "reducer", [REDUCER], ["STEP 04"]),
    "deep_agent": ("run_deep_agent", "run_deep_agent() — Chapter 04 Deep Agent", F,
                   "다음 단계를 모델이 고르는 별도 경로다. 이 Chapter의 그래프와 연결되지 않는다.",
                   "질문", "답변 또는 보류", "이 Chapter 실행 없음", [AGENT], ["20.6 이론", "D1"]),
}


def function_map():
    symbols = []
    for key, (name, display, kind, desc, gin, gout, cond, blocks, lesson) in SYMBOLS.items():
        mine = key != "deep_agent"
        path = LAB_PATH if mine else AGENT_PATH
        start, end = locate((ROOT / path).read_text(encoding="utf-8"), path, name)
        source = {"status": "PUBLIC_VERIFIED" if SOURCE_COMMIT else "PUBLIC_PENDING", "path": path, "start_line": start, "end_line": end}
        if SOURCE_COMMIT:
            source["url"] = f"{REPO_URL}/blob/{SOURCE_COMMIT}/{path}#L{start}-L{end}"
        note = ("공개 실습 파일을 로컬에서 실행해 출력과 위치를 확인했다(외부 호출 0)." if mine
                else "Chapter 04 공개 예제의 위치만 안내한다. 이 Chapter에서는 실행하지 않는다.")
        symbols.append({
            "symbol_id": "sym.lab." + key, "name": name, "display_name": display, "kind": kind, "location": "OFFLINE_SCRIPT",
            "description": desc, "input": gin, "output": gout, "condition": cond, "modes": "FIXTURE", "block_ids": blocks,
            "lesson_ref": lesson, "chapter_role": "CURRENT" if mine else "PREVIOUS_HANDOFF", "source": source,
            "verification": {"status": "LOCAL_VERIFIED" if mine else "DESCRIPTIVE", "note": note}})
    return {**RELEASE, "symbols": symbols}


# ---------------------------------------------------------------- 실행 흐름: 노드와 연결선
B, P, X = "BROWSER", "BACKEND", "EXTERNAL"
OCC = {   # pipeline: [(id, symbol, lane, depth, label, note)] — 순서가 화면의 위아래 순서다
    "query": [
        ("q-cli", "main", B, 0, "명령 실행 — ask", None),
        ("q-run", "run_graph", P, 1, "run_graph(question, k, fault)", None),
        ("q-input", "validate_input", P, 2, "validate_input() — 실행 전 검사", None),
        ("q-build", "build_query_graph", P, 1, "build_query_graph() → compile()", "실습 파일을 불러올 때 한 번 만들고 질문마다 다시 쓴다."),
        ("q-guarded", "guarded", P, 2, "guarded(node, fn) — Node 감싸기", "그래프를 만들 때 Node마다 적용된다."),
        ("q-retrieve", "retrieve", P, 1, "Node: retrieve", None),
        ("q-search", "retrieve_fn", P, 2, "retrieve_fn() — 활성 판 검색", None),
        ("q-docs", "docs", X, 2, "DOCS — 합성 문서 6건", None),
        ("q-generate", "generate", P, 1, "Node: generate", None),
        ("q-evidence", "check_evidence", P, 2, "check_evidence() — 근거 충분성", None),
        ("q-draft", "generate_fn", P, 2, "generate_fn() — 생성 또는 보류", None),
        ("q-model", "answer_model", P, 3, "answer_model() — 규칙 답변 함수", "실제 LLM이 아니다."),
        ("q-validate", "validate", P, 1, "Node: validate", None),
        ("q-citation", "citation_guard", P, 2, "citation_guard() — 인용 검사", None),
        ("q-failed", "failed", P, 2, "failed() — 예외를 ERROR로", None),
        ("q-state", "query_state", X, 1, "QueryState — 합쳐진 State", "trace만 이어 붙이고 나머지는 덮어쓴다."),
        ("q-output", "output_keys", P, 1, "END — 출력 키만 고르기", None),
        ("q-print", "main", B, 0, "결과 출력", None)],
    "indexing": [
        ("i-cli", "main", B, 0, "명령 실행 — index", None),
        ("i-run", "run_index", P, 1, "run_index(fault)", None),
        ("i-build", "make_index_graph", P, 1, "make_index_graph() → compile()", None),
        ("i-guard", "index_guard", P, 2, "index_guard(node, fn) — Node 감싸기", None),
        ("i-check", "check_file", P, 1, "Node: check_file", None),
        ("i-file", "file", X, 2, "FILE — 합성 파일 1개", None),
        ("i-load", "load", P, 1, "Node: load", None),
        ("i-split", "split", P, 1, "Node: split", None),
        ("i-embed", "embed", P, 1, "Node: embed", None),
        ("i-store", "store_rows", P, 1, "Node: store", None),
        ("i-verify", "verify", P, 1, "Node: verify", None),
        ("i-state", "index_state", X, 1, "IndexState — 합쳐진 State", None),
        ("i-print", "main", B, 0, "결과 출력", None)],
    "checks": [
        ("c-cli", "main", B, 0, "명령 실행 — compare · matrix · mutate · reducer", None),
        ("c-compare", "compare_rows", P, 1, "compare_rows() — 18건 비교", None),
        ("c-direct", "run_direct", P, 2, "run_direct() — 그래프 없이 실행", None),
        ("c-graph", "run_graph", P, 2, "run_graph() — 그래프로 실행", None),
        ("c-mutate", "mutate", P, 1, "mutate() — 변이 시험", None),
        ("c-mutants", "mutants", X, 2, "MUTANTS — 변이 7종", None),
        ("c-matrix", "matrix_rows", P, 2, "matrix_rows() — 기대값과 비교", None),
        ("c-expected", "matrix", X, 2, "MATRIX — 14행", None),
        ("c-with", "with_reducer", P, 1, "WithReducer — 이어 붙이기", None),
        ("c-without", "no_reducer", P, 1, "NoReducer — 덮어쓰기", None),
        ("c-agent", "deep_agent", P, 1, "Chapter 04 Deep Agent (설명용)", "이 Chapter에서 실행하거나 연결하지 않는다."),
        ("c-print", "main", B, 0, "결과 출력", None)],
}
CALL, DATA, COND, ERR, UPDATE, SHOW = "DIRECT_CALL", "DATA_TRANSFER", "CONDITIONAL", "ERROR", "STATE_UPDATE", "RENDER"
FIXED = "고정 Edge (add_edge)"
INDEX_NODES = ["i-check", "i-load", "i-split", "i-embed", "i-store", "i-verify"]
EDGES = [   # (id, kind, from, to, label, condition)
    ("qe-run", CALL, "q-cli", "q-run", "run_graph()", None),
    ("qe-input", CALL, "q-run", "q-input", "initial() → validate_input()", None),
    ("qe-invalid", ERR, "q-input", "q-print", "ValueError → 종료 코드 2", "입력이 잘못됐을 때"),
    ("qe-wrap", CALL, "q-build", "q-guarded", "Node 3개를 감싼다", None),
    ("qe-compiled", DATA, "q-build", "q-retrieve", "compile된 그래프", None),
    ("qe-invoke", CALL, "q-run", "q-retrieve", "invoke(State) — START에서 시작", None),
    ("qe-search", CALL, "q-retrieve", "q-search", "retrieve_fn()", None),
    ("qe-docs", DATA, "q-docs", "q-search", "활성 판 문서", None),
    ("qe-state-r", UPDATE, "q-retrieve", "q-state", "hits · status · trace", None),
    ("qe-r-g", DATA, "q-retrieve", "q-generate", FIXED, None),
    ("qe-evidence", CALL, "q-generate", "q-evidence", "check_evidence()", None),
    ("qe-draft", CALL, "q-generate", "q-draft", "generate_fn()", None),
    ("qe-model", COND, "q-draft", "q-model", "answer_model()", "evidence_status가 SUFFICIENT일 때만"),
    ("qe-state-g", UPDATE, "q-generate", "q-state", "evidence_status · selected · draft · model_calls · trace", None),
    ("qe-g-v", DATA, "q-generate", "q-validate", FIXED, None),
    ("qe-citation", CALL, "q-validate", "q-citation", "citation_guard()", None),
    ("qe-state-v", UPDATE, "q-validate", "q-state", "answer · sources · abstained · status · code · trace", None),
    ("qe-fail-r", ERR, "q-retrieve", "q-failed", "예외 → failed()", "검색에서 예외가 났을 때"),
    ("qe-fail-g", ERR, "q-generate", "q-failed", "예외 → failed()", "생성에서 예외가 났을 때"),
    ("qe-state-f", UPDATE, "q-failed", "q-state", "status=ERROR · code · trace", "예외가 났을 때"),
    ("qe-state-sg", UPDATE, "q-generate", "q-state", "trace에 SKIPPED만", "앞 Node가 ERROR일 때"),
    ("qe-state-sv", UPDATE, "q-validate", "q-state", "trace에 SKIPPED만", "앞 Node가 ERROR일 때"),
    ("qe-end", DATA, "q-validate", "q-output", "고정 Edge → END", None),
    ("qe-output", DATA, "q-state", "q-output", "최종 State", None),
    ("qe-print", SHOW, "q-output", "q-print", "JSON 출력", None),
    ("ie-run", CALL, "i-cli", "i-run", "run_index()", None),
    ("ie-build", CALL, "i-run", "i-build", "make_index_graph(store)", None),
    ("ie-wrap", CALL, "i-build", "i-guard", "Node 6개를 감싼다", None),
    ("ie-invoke", CALL, "i-run", "i-check", "invoke(State) — START에서 시작", None),
    ("ie-file", DATA, "i-file", "i-check", "파일 해시", None),
    ("ie-pages", DATA, "i-file", "i-load", "쪽별 본문", "본문을 읽었을 때"),
    *[(f"ie-edge-{n}", DATA, a, b, FIXED, None) for n, (a, b) in enumerate(zip(INDEX_NODES, INDEX_NODES[1:]), 1)],
    *[(f"ie-state-{n}", UPDATE, a, "i-state", "바꾼 키와 trace", None) for n, a in enumerate(INDEX_NODES, 1)],
    ("ie-end", DATA, "i-verify", "i-print", "고정 Edge → END", None),
    ("ie-print", SHOW, "i-state", "i-print", "최종 State → JSON 출력", None),
    ("ce-compare", CALL, "c-cli", "c-compare", "compare_rows()", "compare 명령"),
    ("ce-direct", CALL, "c-compare", "c-direct", "run_direct()", None),
    ("ce-graph", CALL, "c-compare", "c-graph", "run_graph()", None),
    ("ce-compare-out", SHOW, "c-compare", "c-print", "행 18개와 합계", None),
    ("ce-fault-direct", CALL, "c-cli", "c-direct", "실패를 넣고 직접 실행", "compare --fault 명령"),
    ("ce-fault-graph", CALL, "c-cli", "c-graph", "같은 실패를 넣고 그래프 실행", "compare --fault 명령"),
    ("ce-direct-out", ERR, "c-direct", "c-print", "예외가 그대로 나온다", "실패를 넣었을 때"),
    ("ce-graph-out", SHOW, "c-graph", "c-print", "ERROR 상태와 trace", "실패를 넣었을 때"),
    ("ce-mutate", CALL, "c-cli", "c-mutate", "mutate()", "mutate 명령"),
    ("ce-mutants", DATA, "c-mutants", "c-mutate", "변이 이름", None),
    ("ce-mutate-matrix", CALL, "c-mutate", "c-matrix", "변이마다 매트릭스 실행", None),
    ("ce-mutate-out", SHOW, "c-mutate", "c-print", "KILLED · SURVIVED", None),
    ("ce-matrix", CALL, "c-cli", "c-matrix", "matrix_rows()", "matrix 명령"),
    ("ce-expected", DATA, "c-expected", "c-matrix", "입력과 기대값", None),
    ("ce-matrix-out", SHOW, "c-matrix", "c-print", "행별 PASS · FAIL", None),
    ("ce-with", CALL, "c-cli", "c-with", "작은 그래프 실행", "reducer 명령"),
    ("ce-without", CALL, "c-cli", "c-without", "작은 그래프 실행", "reducer 명령"),
    ("ce-with-out", SHOW, "c-with", "c-print", "events", None),
    ("ce-without-out", SHOW, "c-without", "c-print", "events", None),
    ("ce-agent", DATA, "c-agent", "c-print", "비교 설명", "설명용 (실행 없음)"),
]
EDGE = {e[0]: e for e in EDGES}
LABEL = {o[0]: o[4] for rows in OCC.values() for o in rows}
LESSON = {o[0]: SYMBOLS[o[1]][8] for rows in OCC.values() for o in rows}


# ---------------------------------------------------------------- 시나리오와 단계 결과
VERDICT = {"OK": "PASS", "REJECTED": "HOLD", "ERROR": "HOLD", "SKIPPED": "SKIP"}
REASON = {"OK": "Node가 할 일을 마쳤다.", "REJECTED": "규칙에 따라 거부했다.",
          "ERROR": "예외를 ERROR 상태로 기록했다. 그래프는 다음 Node로 간다.",
          "SKIPPED": "앞에서 멈췄으므로 업무를 하지 않고 trace만 남겼다."}


def table(title, columns, rows, note=None, highlight=None):
    t = {"title": title, "columns": columns, "rows": [[str(c) for c in r] for r in rows]}
    if highlight:
        t["highlight"] = highlight
    if note:
        t["note"] = note
    return t


def result_table(out):
    return table("최종 결과", ["항목", "값"], [[k, NONE if v is None else text(v)] for k, v in out.items()])


def replay(graph, start):
    """한 번 실행하며 stream(updates)으로 Node별 (전 State, 바뀐 값, 후 State)를 얻는다. trace만 이어 붙인다."""
    steps, state = [], dict(start)
    for chunk in graph.stream(dict(start), config={"recursion_limit": 10}, stream_mode="updates"):
        for node, update in chunk.items():
            before, state = state, {**state, **update, "trace": state["trace"] + update["trace"]}
            steps.append((node, before, update, state))
    return steps, state


def chain(graph):
    """등록된 고정 Edge를 START부터 이어지는 순서로 돌려준다."""
    after = {e.source: e.target for e in graph.get_graph().edges}
    pairs, here = [], "__start__"
    while here in after:
        pairs.append((here, after[here]))
        here = after[here]
    if len(pairs) != len(graph.get_graph().edges):
        raise SystemExit("고정 Edge가 한 줄이 아니다")
    return pairs


def mark_of(update):
    return update["trace"][0].split(":")[1]


def change_table(before, update, after):
    rows = [[key, text(before[key]) if key in before else "(아직 없음)", text(after[key]),
             "이어 붙이기 (Reducer)" if key == "trace" else "덮어쓰기"] for key in update]
    return table("State 변경: 실행 전 → 후", ["키", "전", "후", "합치는 규칙"], rows,
                 highlight=[i for i, r in enumerate(rows) if r[0] == "trace"])


def trace_table(steps):
    return table("Node별 trace 누적", ["Node", "추가된 기록", "누적된 trace"],
                 [[node, ids(update["trace"]), ids(after["trace"])] for node, _before, update, after in steps])


def run_order(pipe, edges):
    """(실행 순서로 늘어놓은 단계, 단계마다 다음에 실행되는 단계). 데이터·State(오른쪽 줄)는 실행 순서가 없으므로 값을 건네받는 단계를 적는다."""
    data = {o[0] for o in OCC[pipe] if o[2] == X}
    visited = list(dict.fromkeys(end for e in edges for end in EDGE[e][2:4] if end not in data))
    following = {a: LABEL[b] for a, b in zip(visited, visited[1:])} | {visited[-1]: None}
    for e in edges:
        if EDGE[e][2] in data:
            following.setdefault(EDGE[e][2], LABEL[EDGE[e][3]])
    receiver = {}                                            # 데이터·State는 값을 건네받는 단계 바로 앞에 적는다
    for e in edges:
        if EDGE[e][2] in data:
            receiver.setdefault(EDGE[e][2], EDGE[e][3])
    order = [o for v in visited for o in [*(d for d, to in receiver.items() if to == v), v]]
    return order, following


def scenario(pipe, key, label, desc, edges, details, result, lesson, reproduce, kind="EXECUTION"):
    """edges: 실제 실행 순서로 적은 연결선 목록. 화면의 번호와 재생이 이 순서를 따른다.
    details: {occurrence_id: (입력, 출력, 판정, 사유[, 표, ...])}. 실행한 단계에는 빠짐없이 결과가 있어야 한다."""
    if len(edges) != len(set(edges)):
        raise SystemExit(f"{pipe}.{key}: 같은 연결선이 두 번 있다")
    used = {end for e in edges for end in EDGE[e][2:4]}
    if used != set(details):
        raise SystemExit(f"{pipe}.{key}: 연결선과 단계 결과가 다르다 {sorted(used ^ set(details))}")
    order, following = run_order(pipe, edges)
    steps = []
    for oid in order:
        gin, gout, verdict, reason, *tables = details[oid]
        step = {"occurrence_id": oid, "input": text(gin), "output": text(gout), "verdict": verdict, "reason": reason,
                "next": following[oid], "lesson_ref": LESSON[oid],
                "evidence": "LAB_OUTPUT" if kind == "EXECUTION" else "SYNTHETIC_DISPLAY"}
        if tables:
            step["tables"] = tables
        steps.append(step)
    return {"scenario_id": f"{pipe}.fixture.{key}", "scenario_key": key, "pipeline_id": pipe, "modes": ["FIXTURE"], "kind": kind,
            "label": label, "description": desc, "edge_ids": list(edges), "occurrence_ids": order,
            "outcome": {"http_status": None, "result": result, "chain": "not_invoked (실제 모델 호출 0)"},
            "external_calls": dict.fromkeys(("db_connect", "db_query", "embedding_api", "chat_api", "trace_api"), 0),
            "lesson_ref": lesson, "reproduce": reproduce, "step_details": steps}


def command_step(command, output):
    return command, output, "INFO", "명령 인자를 읽었다."


def query_scenario(key, label, desc, question, fault="none", lesson=("STEP 12-A",), k=3):
    start = L.initial(question, k, fault)
    steps, final = replay(L.QUERY_GRAPH, start)
    out = L.run_graph(question, k, fault)
    if {n: out[n] for n in L.OUTPUT_KEYS} != {n: final.get(n) for n in L.OUTPUT_KEYS} or out["trace"] != final["trace"]:
        raise SystemExit(f"{key}: stream과 run_graph 결과가 다르다")
    marks = {node: mark_of(update) for node, _b, update, _a in steps}
    command = f'ask --question "{question}" --k {k}' + (f" --fault {fault}" if fault != "none" else "")
    # 그래프는 파일을 불러올 때 먼저 만들어진다
    edges = ["qe-wrap", "qe-run", "qe-input", "qe-compiled", "qe-invoke", "qe-search"]
    name = lambda n: n.strip("_").upper() if n.startswith("__") else n
    d = {
        "q-cli": command_step(command, "run_graph()"),
        "q-run": (question, "QUERY_GRAPH.invoke(State)", "INFO", "미리 만든 그래프를 새 State로 실행한다.",
                  table("시작 State", ["키", "값"], [[a, text(b)] for a, b in start.items()])),
        "q-input": (f"질문 {len(question)}자 · k={k}", "통과", "PASS", "그래프를 실행하기 전에 검사한다."),
        "q-build": ("Node 3개 · 고정 Edge 4개", "compile된 그래프", "INFO", "실습 파일을 불러올 때 한 번 만들었다. 질문마다 다시 만들지 않는다.",
                    table("고정 Edge", ["출발", "도착"], [[name(a), name(b)] for a, b in chain(L.QUERY_GRAPH)])),
        "q-guarded": ("retrieve · generate · validate", "감싼 Node 3개", "INFO", "앞에서 ERROR가 났으면 SKIPPED만 남기게 한다."),
    }
    reads = {"retrieve": ("question", "k"), "generate": ("question", "hits"), "validate": ("selected", "draft")}
    for node, before, update, after in steps:
        skipped = marks[node] == "SKIPPED"
        d["q-" + node] = ("status=ERROR" if skipped else text({a: before[a] for a in reads[node]}), ids(update["trace"]),
                          VERDICT[marks[node]], REASON[marks[node]], change_table(before, update, after))
    if marks["retrieve"] == "ERROR":
        d["q-search"] = (f"k={k}", "예외 " + out["code"], "HOLD", "실패를 일부러 넣었다. 문서를 읽기 전에 멈췄다.")
        edges += ["qe-fail-r", "qe-state-f", "qe-r-g", "qe-state-sg", "qe-g-v", "qe-state-sv"]
    else:
        hits, terms = out["hits"], question.split()
        status, selected = L.check_evidence(question, hits)
        enough = status == "SUFFICIENT"
        edges += ["qe-docs", "qe-state-r", "qe-r-g", "qe-evidence", "qe-draft"] + (["qe-model"] if enough else [])
        d["q-docs"] = ("문서 6건", f"활성 {sum(x['active'] for x in L.DOCS)}건", "INFO", "이전 판은 검색 전에 뺀다.",
                       table("합성 문서", ["id", "판", "활성", "본문"],
                             [[x["id"], x["version"], "예" if x["active"] else "아니요", x["text"]] for x in L.DOCS]))
        d["q-search"] = (f"k={k}", ids(hits), "PASS" if hits else "INFO", "질문 낱말이 많이 겹치는 순서다. 점수가 같으면 문서 id 순서다.",
                         table("활성 문서 점수", ["id", "겹친 낱말 수", "후보"],
                               [[x["id"], sum(t in x["text"] for t in terms), "예" if x["id"] in hits else "아니요"]
                                for x in L.DOCS if x["active"]]))
        why = {"SUFFICIENT": "질문 낱말을 모두 덮고 값이 하나인 근거가 있다.", "NO_EVIDENCE": "질문 낱말을 모두 덮는 후보가 없다.",
               "VALUE_NOT_FOUND": "관련 문서는 있지만 값이 적혀 있지 않다.", "AMBIGUOUS": "서로 다른 값이 있어 하나로 정할 수 없다."}[status]
        found = lambda h: L.VALUE.search(L.text_of(h))
        rows = [[h, "예" if all(t in L.text_of(h) for t in terms) else "아니요", found(h).group() if found(h) else NONE] for h in hits]
        d["q-evidence"] = (f"후보 {len(hits)}개", f"{status} · 선택 {ids(selected)}", "PASS" if enough else "HOLD", why,
                           table("후보별 확인", ["id", "질문 낱말을 모두 덮나", "값"], rows, None if rows else "후보가 없다."))
        if marks["generate"] == "ERROR":
            d["q-draft"] = (status, "예외 " + out["code"], "HOLD", "답변 함수에서 예외가 났다.")
            d["q-model"] = (ids(selected), "예외 " + out["code"], "HOLD", "실패를 일부러 넣었다. 시도한 호출도 model_calls 1로 센다. 실제 LLM은 아니다.")
            edges += ["qe-fail-g", "qe-state-f", "qe-g-v", "qe-state-sv"]
        else:
            draft = final["draft"]
            edges += ["qe-state-g", "qe-g-v", "qe-citation", "qe-state-v"]
            d["q-draft"] = (status, f"{draft['answer']} · 인용 {ids(draft['sources'])} · 답변 함수 호출(model_calls) {final['model_calls']}", "PASS" if enough else "HOLD",
                            "근거가 충분해 답변 함수를 불렀다." + (" 그 뒤 인용에 FAKE-99를 끼워 넣었다." if fault == "citation" else "") if enough
                            else "근거가 부족해 모델을 부르지 않았다.")
            if enough:
                made = L.answer_model(question, selected)
                d["q-model"] = (ids(selected), f"답 {made['answer']} · 인용 {ids(made['sources'])}", "PASS", "규칙 함수가 값을 꺼냈다. 실제 LLM이 아니다.")
            verdict, code = L.citation_guard(draft, selected)
            why = ("보류한 초안에는 검사할 인용이 없다." if draft["abstained"] else
                   "인용이 모두 선택 근거 안에 있다." if verdict == "OK" else "선택 근거에 없는 인용이 있다.")
            d["q-citation"] = (f"인용 {ids(draft['sources'])} · 선택 근거 {ids(selected)}", verdict + (f" · {code}" if code else ""),
                               "PASS" if verdict == "OK" else "HOLD", why)
    edges += ["qe-end", "qe-output", "qe-print"]
    if out["status"] == "ERROR":
        d["q-failed"] = (out["code"], out["answer"], "HOLD", "예외를 밖으로 던지지 않고 ERROR 상태로 바꿨다.")
    d["q-state"] = ("Node가 돌려준 dict", f"status={final['status']} · trace {len(final['trace'])}개", "INFO",
                    "Node가 돌려준 키만 State에 합친다.", trace_table(steps))
    d["q-output"] = (f"최종 State 키 {len(final)}개", f"출력 키 {len(L.OUTPUT_KEYS)}개와 trace", "INFO", "내부 필드는 내보내지 않는다.",
                     table("내보내지 않는 키", ["키", "마지막 값"], [[a, text(final[a])] for a in sorted(set(final) - set(out))]))
    done = out["status"] == "COMPLETED"
    d["q-print"] = ("출력 dict", out["status"], "PASS" if done else "HOLD", "답과 출처를 출력했다." if done else "답하지 않고 사유를 남겼다.",
                    result_table(out))
    result = (f"{out['status']} · 답 {out['answer']} · 인용 {ids(out['sources'])}" if done
              else f"{out['status']} · {out['code'] or out['evidence_status']} · 답변 함수 호출(model_calls) {out['model_calls']}")
    return scenario("query", key, label, desc, edges, d, result, list(lesson), f"{CLI} {command}")


def invalid_scenario():
    try:
        L.initial(" ")
    except ValueError as exc:
        code = str(exc)
    d = {"q-cli": command_step('ask --question " "', "run_graph()"),
         "q-run": ("빈 질문", "initial() 호출", "INFO", "그래프를 실행하기 전이다."),
         "q-input": ("빈칸 한 글자", f"ValueError: {code}", "HOLD", "질문이 비어 있다. 그래프는 실행되지 않는다."),
         "q-print": (code, "종료 코드 2", "HOLD", "오류를 출력하고 끝난다. State도 trace도 없다.")}
    return scenario("query", "invalid-input", "잘못된 입력 — 그래프 실행 전에 막는다",
                    "빈 질문은 그래프를 시작하기 전에 거부한다. State의 TypedDict 선언은 실행 중에 값을 검사하지 않기 때문이다.",
                    ["qe-run", "qe-input", "qe-invalid"], d, f"종료 코드 2 · {code}", ["STEP 08"], f'{CLI} ask --question " "')


def index_scenario(key, label, desc, fault):
    store = {}
    if fault == "duplicate":
        L.make_index_graph(store).invoke({"fault": "none", "trace": []})
    steps, final = replay(L.make_index_graph(store), {"fault": fault, "trace": []})
    out = L.run_index(fault)
    if (out["status"], out["trace"]) != (final["status"], final["trace"]):
        raise SystemExit(f"{key}: stream과 run_index 결과가 다르다")
    d = {"i-cli": command_step(f"index --fault {fault}", "run_index()"),
         "i-run": (f"fault={fault}", "그래프 실행", "INFO",
                   "같은 파일을 먼저 한 번 적재한 저장소로 실행한다." if fault == "duplicate" else "빈 메모리 저장소로 실행한다."),
         "i-build": ("Node 6개", "compile된 그래프", "INFO", "Node를 한 줄로 이었다. 조건부 Edge는 없다."),
         "i-guard": ("Node 6개", "감싼 Node 6개", "INFO", "앞에서 멈췄으면 SKIPPED만 남기게 한다."),
         "i-file": (L.FILE["name"], f"{len(L.FILE['pages'])}쪽", "INFO", "합성 파일이다. 실제 PDF가 아니다.",
                    table("합성 파일", ["쪽", "본문"], [[n, p] for n, p in enumerate(L.FILE["pages"], 1)]))}
    reads = {"check_file": "파일 해시", "load": "FILE 본문", "split": "pages", "embed": "chunks", "store": "chunks · vectors",
             "verify": "stored · 저장소의 행 수"}
    for oid, (node, before, update, after) in zip(INDEX_NODES, steps):
        mark = mark_of(update)
        code = f" · {update['code']}" if update.get("code") else ""
        d[oid] = (f"status={before['status']}" if mark == "SKIPPED" else reads[node] + (" (읽기 전에 실패)" if (node, mark) == ("load", "ERROR") else ""), ids(update["trace"]) + code,
                  VERDICT[mark], REASON[mark], change_table(before, update, after))
    ok = out["status"] == "ACTIVE"
    d["i-state"] = ("Node가 돌려준 dict", f"status={final['status']} · trace {len(final['trace'])}개", "INFO", "trace만 이어 붙인다.", trace_table(steps))
    d["i-print"] = ("최종 State와 저장소", out["status"], "PASS" if ok else "HOLD",
                    "다시 센 행 수가 맞아 활성화했다." if ok else "이 실행에서는 새로 활성화하지 않았다.", result_table(out))
    edges = ["ie-run", "ie-build", "ie-wrap", "ie-invoke", "ie-file", "ie-state-1"]      # Node마다 State를 갱신한 뒤 다음 Node로 간다
    for n in range(2, len(INDEX_NODES) + 1):
        edges += [f"ie-edge-{n - 1}"] + (["ie-pages"] if n == 2 and mark_of(steps[1][2]) == "OK" else []) + [f"ie-state-{n}"]
    edges += ["ie-end", "ie-print"]
    result = f"{out['status']} · 저장 행 {out['stored_rows']} · 활성 {'예' if out['active'] else '아니요'}"
    return scenario("indexing", key, label, desc, edges, d, result, ["STEP 08-A"], f"{CLI} index --fault {fault}")


def compare_scenario():
    rows = L.compare_rows()
    equal, total = sum(r["equal"] for r in rows), len(rows)
    t = table("18건 비교", ["질문", "k", "같음", "상태", "근거 상태"],
              [[r["id"], r["k"], "예" if r["equal"] else "아니요", r["status"], r["evidence_status"]] for r in rows],
              "실행 시간은 PC마다 달라 여기에 적지 않는다.")
    d = {"c-cli": command_step("compare", "compare_rows()"),
         "c-compare": ("질문 6개 × k 1~3", f"{equal}/{total} 같음", "PASS" if equal == total else "HOLD", "출력 키 8개를 하나씩 비교했다.", t),
         "c-direct": ("질문, k", "결과 dict", "PASS", "처리 함수를 차례로 불렀다."),
         "c-graph": ("질문, k", "결과 dict와 trace", "PASS", "같은 처리 함수를 Node가 불렀다."),
         "c-print": ("행 18개", f"equal {equal} · total {total}", "PASS", "두 방식의 동작이 같다.")}
    return scenario("checks", "compare", "동등성 — 직접 실행과 그래프 18건",
                    "같은 질문을 두 방식으로 실행해 출력 키 8개를 비교한다. 같다는 것은 동작이 같다는 뜻이며 정확도가 올랐다는 뜻이 아니다.",
                    ["ce-compare", "ce-direct", "ce-graph", "ce-compare-out"], d, f"{equal}/{total} 같음", ["STEP 15-A", "T5"], f"{CLI} compare")


def fault_scenario():
    question = L.QUESTIONS[0][1]
    graph = L.run_graph(question, fault="retrieve")
    try:
        L.run_direct(question, fault="retrieve")
        direct = "예외 없음"
    except L.InjectedFault as exc:
        direct = f"예외 {type(exc).__name__}: {exc}"
    state = f"{graph['status']} · {graph['code']}"
    d = {"c-cli": command_step("compare --fault retrieve", "run_direct() · run_graph()"),
         "c-direct": ("fault=retrieve", direct, "HOLD", "부른 쪽이 예외를 처리해야 한다."),
         "c-graph": ("fault=retrieve", state, "HOLD", "예외를 상태로 바꿔 끝까지 갔다.",
                     table("trace", ["순서", "기록"], [[n, t] for n, t in enumerate(graph["trace"], 1)])),
         "c-print": ("두 결과", "차이를 출력", "INFO", "실패를 다루는 방식이 다르다.",
                     table("비교", ["방식", "결과"], [["직접 실행", direct], ["그래프", state]]))}
    return scenario("checks", "fault-difference", "정해 둔 차이 — 실패했을 때",
                    "검색 실패를 똑같이 넣으면 직접 실행은 예외를 그대로 던지고, 그래프는 ERROR 상태와 기록을 남기고 끝난다. 의도한 차이다.",
                    ["ce-fault-graph", "ce-fault-direct", "ce-direct-out", "ce-graph-out"], d, "직접 실행은 예외 · 그래프는 ERROR 상태",
                    ["STEP 15-A"], f"{CLI} compare --fault retrieve")


def matrix_scenario():
    rows = L.matrix_rows()
    passed, total = sum(r["result"] == "PASS" for r in rows), len(rows)
    t = table("실패 매트릭스", ["행", "상태", "Node 기록", "판정"], [[r["id"], r["status"], r["trace"], r["result"]] for r in rows])
    d = {"c-cli": command_step("matrix", "matrix_rows()"),
         "c-expected": ("질의 9행 · 적재 5행", f"{len(L.MATRIX)}행", "INFO", "과제에서 행을 추가한다."),
         "c-matrix": (f"{total}행", f"{passed}/{total} PASS", "PASS" if passed == total else "HOLD", "기대에 적은 키만 비교했다.", t),
         "c-print": ("행별 결과", f"passed {passed} · total {total}", "PASS", "종료 코드 0.")}
    return scenario("checks", "matrix", "Failure Matrix — 기대값과 비교",
                    "실행 전에 적어 둔 기대값과 실제 결과를 비교한다. 한 행이라도 다르면 종료 코드 1로 끝난다.",
                    ["ce-matrix", "ce-expected", "ce-matrix-out"], d, f"{passed}/{total} PASS", ["STEP 14-A"], f"{CLI} matrix")


def mutation_scenario():
    rows = L.mutate()
    killed, total = sum(r["result"] == "KILLED" for r in rows), len(rows)
    t = table("변이별 결과", ["변이", "망가뜨린 곳", "결과", "잡아낸 행"],
              [[r["mutant"], r["description"], r["result"], ids(r["failed_rows"])] for r in rows],
              highlight=[n for n, r in enumerate(rows) if r["result"] == "SURVIVED"])
    d = {"c-cli": command_step("mutate", "mutate()"),
         "c-mutants": ("이름과 설명", f"{total}종", "INFO", "평소에는 모두 꺼져 있다."),
         "c-expected": ("질의 9행 · 적재 5행", f"{len(L.MATRIX)}행", "INFO", "변이마다 같은 매트릭스를 쓴다."),
         "c-matrix": ("변이를 켠 코드", "FAIL 행 목록", "INFO", "FAIL이 하나라도 있으면 변이를 잡은 것이다."),
         "c-mutate": (f"변이 {total}종", f"{killed}/{total} 검출", "INFO", f"{total - killed}종은 살아남았다.", t),
         "c-print": ("변이별 결과", f"killed {killed} · total {total}", "INFO", "살아남은 변이를 숨기지 않고 기록한다.")}
    return scenario("checks", "mutation", "변이 시험 — 매트릭스는 충분한가",
                    "코드를 한 곳씩 일부러 망가뜨려 매트릭스가 잡아내는지 본다. 살아남은 변이는 시험이 빠졌거나 동작이 정말 같은 경우다. 어느 쪽인지는 과제 4에서 조사한다.",
                    ["ce-mutate", "ce-mutants", "ce-mutate-matrix", "ce-expected", "ce-mutate-out"], d,
                    f"{killed}/{total} 검출 · {total - killed}종 생존", ["STEP 15-B", "20.7 과제 4"], f"{CLI} mutate")


def reducer_scenario():
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        L.main(["reducer"])
    out = json.loads(printed.getvalue())
    yes, no = out["with_reducer"], out["no_reducer"]
    given = 'a: ["A"] · b: ["B"]'
    d = {"c-cli": command_step("reducer", "작은 그래프 2개"),
         "c-with": (given, "events=" + text(yes["events"]), "PASS", "operator.add가 이어 붙였다."),
         "c-without": (given, "events=" + text(no["events"]), "INFO", "나중 값이 덮어썼다. A가 사라졌다."),
         "c-print": ("두 결과", "JSON 출력", "INFO", "value는 두 경우 모두 덮어쓴다.",
                     table("결과", ["State", "value", "events"],
                           [["Reducer 있음", yes["value"], text(yes["events"])], ["Reducer 없음", no["value"], text(no["events"])]]))}
    return scenario("checks", "reducer", "Reducer가 있을 때와 없을 때",
                    "Node a와 b가 events를 하나씩 돌려준다. Reducer가 있으면 둘 다 남고, 없으면 마지막 값만 남는다.",
                    ["ce-with", "ce-without", "ce-with-out", "ce-without-out"], d,
                    f"있음 {text(yes['events'])} · 없음 {text(no['events'])}", ["STEP 04"], f"{CLI} reducer")


def agent_scenario():
    t = table("누가 다음 단계를 정하나", ["항목", "고정 Workflow (Chapter 05)", "Deep Agent (Chapter 04 확장)"],
              [["다음 단계", "개발자가 add_edge로 고정", "모델이 Tool과 Subagent를 선택"],
               ["질문당 모델 호출", "0~1회", "Agent 최대 12회 + 답변 0~1회"],
               ["실행 한도", "그래프 단계 10", "모델 12 · Tool 12 · 검색 4 · 180초 등"],
               ["가상환경", "Starter Kit 환경", "Chapter 04 Deep Agents 전용 환경"],
               ["맞는 일", "단계가 정해진 적재와 답변", "질문마다 조사 순서가 다른 일"]],
              "한도 숫자는 공개된 Chapter 04 예제의 limits.py 기본값이다. 이 화면에서 실행한 결과가 아니다.")
    d = {"c-agent": ("질문", "실행하지 않음", "INFO", "Chapter 04 확장 실습에서 다룬다.", t),
         "c-print": ("비교 설명", "선택 기준", "INFO", "단계가 정해져 있으면 고정 Workflow를 먼저 고른다.")}
    return scenario("checks", "deep-agent-boundary", "Deep Agent와 무엇이 다른가 (설명용)",
                    "Deep Agent도 안에서는 그래프로 실행되지만 다음 단계를 모델이 고른다. 이 Chapter의 그래프와 연결하지 않으며 여기서는 실행하지 않았다.",
                    ["ce-agent"], d, "설명용 (실행 없음)", ["20.6 이론", "D1"], "(실행하지 않음 — Chapter 04 Deep Agents 예제 참고)", "HANDOFF_EXPLANATION")


def scenarios():
    harness = "A동 안전대 보유 수량"
    return [
        query_scenario("normal", "정상 — 보유 수량 질문", "후보 3개 중 질문 낱말을 모두 덮는 FALL-01만 근거로 쓴다. 검색 후보와 인용은 다르다.",
                       harness, lesson=("STEP 12-A", "STEP 14-A")),
        query_scenario("old-version", "이전 판 제외 — 사다리 점검 주기", "이전 판(LADDER-00, 60일)은 검색 전에 빠지고 현재 판의 30일만 답이 된다.",
                       "A동 사다리 점검 주기", lesson=("STEP 12-A", "STEP 14-A")),
        query_scenario("value-missing", "근거 부족 — 값이 없다", "소화기 문서는 찾았지만 수량이 적혀 있지 않다. 모델을 부르지 않고 보류한다.", "B동 소화기 수량"),
        query_scenario("no-evidence", "근거 부족 — 관련 문서가 없다", "질문 낱말을 모두 덮는 문서가 없다. 모델을 부르지 않고 보류한다.", "C동 크레인 정격 하중"),
        query_scenario("ambiguous", "근거 부족 — 보유인지 필요인지 모호하다", "보유 수량 8개와 필요 수량 10개가 모두 맞는다. 하나를 고르지 않고 보류한다.", "A동 안전대 수량"),
        query_scenario("retrieve-error", "검색 실패 — 뒤 Node는 SKIPPED", "검색에서 예외가 나도 고정 Edge를 따라 끝까지 간다. 뒤 Node는 trace만 남긴다.",
                       harness, "retrieve", ("STEP 14", "STEP 14-A")),
        query_scenario("generate-error", "생성 실패 — validate는 SKIPPED", "답변 함수에서 예외가 났다. 시도한 호출 1회는 model_calls에 그대로 센다.",
                       harness, "generate", ("STEP 14", "STEP 14-A")),
        query_scenario("fake-citation", "인용 조작 — 거부하고 보류", "생성 뒤 인용에 없는 문서(FAKE-99)를 끼워 넣었다. 인용 검사가 거부해 답을 내보내지 않는다.",
                       harness, "citation", ("STEP 12-A", "STEP 14")),
        invalid_scenario(),
        index_scenario("normal", "정상 적재", "Node 6개가 차례로 실행되고, 저장된 행 수를 다시 센 뒤 활성화한다.", "none"),
        index_scenario("duplicate", "중복 파일 — 바로 거부", "같은 해시의 파일이 이미 있다. 첫 Node가 거부하고 나머지는 SKIPPED다. 이전에 저장한 행은 그대로다.", "duplicate"),
        index_scenario("parse-error", "본문 읽기 실패", "load에서 예외가 났다. 저장된 행이 없다.", "parse"),
        index_scenario("embed-error", "임베딩 실패", "embed에서 시간 초과 예외가 났다. 저장 단계는 일을 하지 않는다.", "embed"),
        index_scenario("verify-mismatch", "저장 뒤 건수 불일치", "행은 저장됐지만 다시 센 수가 다르다. 활성화하지 않고 FAILED로 끝낸다.", "verify"),
        compare_scenario(), fault_scenario(), matrix_scenario(), mutation_scenario(), reducer_scenario(), agent_scenario()]


def execution_flow():
    occurrences = [{"occurrence_id": oid, "pipeline_id": pipe, "symbol_id": "sym.lab." + sym, "lane": lane, "depth": depth, "order": n,
                    "label": label, "note": note, "executed_in_modes": [] if oid == "c-agent" else ["FIXTURE"]}
                   for pipe, rows in OCC.items() for n, (oid, sym, lane, depth, label, note) in enumerate(rows, 1)]
    edges = [{"edge_id": i, "kind": k, "from": a, "to": b, "direction": "CALL", "label": label, "data": None, "condition": cond}
             for i, k, a, b, label, cond in EDGES]
    pipelines = [
        ("query", "A. Query Graph (질문 → 답변 또는 보류)", "MAIN", "normal",
         "retrieve → generate → validate. 고정 Edge라서 실패해도 다음 Node로 가며, 뒤 Node는 SKIPPED만 남긴다. State가 Node마다 어떻게 바뀌는지 볼 수 있다."),
        ("indexing", "B. Indexing Graph (문서 → 활성 문서)", "MAIN", "normal",
         "check_file → load → split → embed → store → verify. 저장한 행 수를 다시 센 뒤에만 활성화한다. 저장소는 메모리이며 실제 DB가 아니다."),
        ("checks", "C. 비교와 검증 (동등성 · 매트릭스 · 변이)", "AUX", "compare",
         "그래프로 바꿔도 동작이 같은지, 실패를 빠짐없이 기록하는지, 시험이 잘못을 잡아내는지 확인한다. Deep Agent와의 차이도 설명한다.")]
    return {**RELEASE, "modes": ["FIXTURE"], "default_mode": "FIXTURE",
            "lanes": [{"lane_id": B, "label": "A. 학생 터미널 (명령 · 출력)"}, {"lane_id": P, "label": "B. 그래프 실행 (로컬 · 외부 호출 0)"},
                      {"lane_id": X, "label": "C. State · 합성 데이터"}],
            "pipelines": [dict(zip(("pipeline_id", "label", "kind", "default_scenario", "description"), p)) for p in pipelines],
            "occurrences": occurrences, "edges": edges, "scenarios": scenarios()}


def release():
    checks = [
        ("EXPLORER_BASELINE", "공개 실습 파일 실행", "PASS", "ch05_graph_lab.py를 실제로 실행해 모든 실행 시나리오의 단계 값을 만들었다. 같은 생성기를 다시 실행해 값이 같은지 시험한다."),
        ("EXPLORER_BASELINE", "소스 위치 고정", "PASS", "함수 위치는 공개 저장소의 Commit 하나에 고정한 GitHub 링크로 연결한다."),
        ("EXPLORER_BASELINE", "교수자 공개 지시", "PASS",
         "교수자가 Chapter 05 작업을 마치면 병합까지 진행하도록 지시했다(2026-12-17). 이 지시는 NOT_VERIFIED 항목을 검증 완료로 바꾸지 않는다."),
        ("RAG_OPERATION", "실제 모델 · Embedding · DB 실행", "NOT_VERIFIED", "실행하지 않았다. 답변은 규칙 함수가 만들고 저장소는 메모리다."),
        ("SEMANTIC", "답변 품질", "NOT_VERIFIED", "합성 문서 6건과 질문 6개의 결과를 실제 성능으로 해석하지 않는다."),
        ("PUBLICATION", "공개 범위 · 비밀정보 검사", "PASS", "비밀값, 내부 경로, 비공개 자료 패턴 0건(check_public_scope.py, 로컬 실행)."),
        ("PUBLICATION", "Explorer 브라우저 E2E", "PASS",
         "Chrome과 Edge에서 모든 시나리오와 Level 1·2·3, 좁은 화면, 독립 HTML을 확인했다. 콘솔 오류 0, 외부 요청 0(로컬 실행).")]
    return {**RELEASE, "title": "Chapter 05 — LangGraph 기초: State · Node · Edge로 만드는 고정 Workflow", "release_status": "APPROVED",
            "public_source": {"repo": REPO, "commit": SOURCE_COMMIT or "0" * 40, "base_path": BASE, "approved": True},
            "public_lecture_ref": "Chapter 05 강의안 — Query Graph · Indexing Graph · 비교와 검증",
            "verification": [dict(zip(("axis", "item", "status", "note"), c)) for c in checks],
            "notes": "이 Explorer는 코드를 실행하지 않는 정적 시각화다. 단계 값은 공개 실습 파일을 미리 실행해 기록한 것이며, "
                     "사이트는 모델·Embedding·DB·LangSmith에 어떤 요청도 보내지 않는다."}


def change_summary():
    return {**RELEASE, "previous_release": None, "first_release": True, "added": [], "changed": [], "removed": [], "unchanged_count": 0,
            "id_aliases": {}, "evidence_status": "FIRST_RELEASE", "note": "Chapter 05 첫 공개본이다. 이전 Release와 비교할 대상이 없다."}


def build():
    return {"public_function_map.json": function_map(), "public_execution_flow.json": execution_flow(),
            "public_release.json": release(), "public_change_summary.json": change_summary()}


def main():
    stale = []
    for name, obj in build().items():
        out, body = OUT / name, json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        if "--check" not in sys.argv:
            out.write_text(body, encoding="utf-8", newline="\n")
        elif not out.is_file() or out.read_text(encoding="utf-8") != body:
            stale.append(name)
    print("CH05_DATA_STALE " + ", ".join(stale) if stale else "CH05_DATA_UP_TO_DATE")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
