"""Chapter 06 Explorer 데이터를 만든다: 공개 실습 파일을 실제로 실행해 단계 결과를 기록한다(외부 호출 0).

실행 흐름·함수 목록·Release·변경 요약을 쓴다. 블록 그림은 build_block_svg.py, Level 1·2 묶음은 build_abstraction.py가 만든다.
소스 링크는 SOURCE_COMMIT에 고정한다. 실습 파일이 바뀌면 SOURCE_COMMIT을 새 공개 Commit으로 바꾸고 다시 실행한다.

사용법: python architecture/scripts/build_control_lab_data.py [--check]      (langgraph가 있는 Starter Kit .venv)
"""
import importlib.util
import json
import sys

from build_graph_lab_data import NONE, ROOT, ids, result_table, table, text       # 추적 끄기도 이 모듈이 한다
from pin_source_links import REPO, REPO_URL, locate

OUT = ROOT / "architecture" / "chapter06"
BASE = "book/lessons/advanced-rag/chapter06"
LAB_PATH = BASE + "/ch06_control_lab.py"
SOURCE_COMMIT = "76b181a194508faf73d895e640db4b36a9afc996"
RELEASE = {"schema_version": "1.0.0", "chapter_id": "ch06", "release_id": "ch06-r1"}
CLI = "python " + LAB_PATH


def load_lab():
    spec = importlib.util.spec_from_file_location("ch06_control_lab_for_explorer", ROOT / LAB_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


L = load_lab()

# ---------------------------------------------------------------- 함수 목록
EDGE_B, ROUTER, COMMAND = ("bb.control." + x for x in ("conditional-edge", "router", "command"))
CKPT, THREAD, OWNER, TURN = ("bb.state." + x for x in ("checkpoint", "thread", "owner", "turn-reset"))
INTERRUPT, APPROVAL = ("bb.approval." + x for x in ("interrupt", "decision"))
EQUAL, MATRIX, MUTATION = ("bb.check." + x for x in ("equivalence", "failure-matrix", "mutation"))
GRAPH, EVIDENCE, ANSWER, INDEXING = ("bb.previous." + x for x in ("graph", "evidence", "answer", "indexing"))
F, D, K = "FUNCTION", "DATA_OBJECT", "CLASS"
ROUTED = "Router가 고른 경우에만 방문"
# key: (이름, 표시 이름, 종류, 설명, 입력, 출력, 조건, 블록, 강의 STEP)
SYMBOLS = {
    "main": ("main", "main() — 실습 명령 해석", F, "명령과 옵션을 읽어 해당 함수를 부르고 결과를 출력한다. 잘못된 입력이면 종료 코드 2로 끝난다.",
             "명령줄 인자", "터미널 출력", "항상", ["bb.engine.langgraph"], ["STEP 01-A"]),
    "run_query": ("run_query", "run_query() — 질문 하나 실행", F, "그래프를 만들어 질문 하나를 실행하고 결과 키 7개와 실행 기록을 돌려준다. 저장하지 않는다.",
                  "question, fault", "결과 dict", "ask · matrix · compare", [GRAPH], ["STEP 04-A"]),
    "turn_input": ("turn_input", "turn_input() — 실행 전 입력 검사", F, "질문 길이와 fault 이름을 그래프 실행 전에 검사한다.",
                   "question, fault", "시작 값 또는 ValueError", "항상", [GRAPH], ["STEP 01-A"]),
    "build_query_graph": ("build_query_graph", "build_query_graph() — 조건 그래프 만들기", F, "Node 6개를 등록하고 조건 Edge 3곳과 고정 Edge로 잇는다.",
                          "saver(선택)", "실행 가능한 그래프", "실행할 때", [EDGE_B, GRAPH], ["STEP 02", "STEP 04-A"]),
    "open_turn": ("open_turn", "open_turn — 이전 턴 비우기", F, "이전 턴의 후보·근거·답·기록을 비운다. trace는 Reducer가 있어 Overwrite로 바꾼다.",
                  "State", "비운 값과 RUNNING", "항상 첫 Node", [TURN], ["STEP 09-A", "STEP 12"]),
    "route_question": ("route_question", "route_question() — 범위 밖인가", F, "질문 전체가 등록된 문장과 같을 때만 abstain을 고른다. State를 바꾸지 않는다.",
                       "State", "다음 Node 이름", "open_turn 뒤", [ROUTER, EDGE_B], ["STEP 02"]),
    "retrieve": ("retrieve", "retrieve — 검색 Node", F, "검색과 근거 충분성 판정을 부르고 결과를 State에 넣는다.",
                 "question, fault", "hits, evidence_status, selected", ROUTED, [GRAPH], ["STEP 02", "STEP 03"]),
    "search": ("search", "search() — 검색과 근거 판정", F, "낱말이 겹치는 문서를 찾고, 질문 낱말을 모두 덮는 문서에 값이 하나만 있는지 본다.",
               "question, fault", "후보, 근거 상태, 고른 근거", "retrieve Node 안", [EVIDENCE], ["STEP 04-A"]),
    "docs": ("DOCS", "DOCS — 합성 문서 4건", D, "가상 현장의 교육용 문서.", None, "문서 4건", "검색할 때", [INDEXING], ["STEP 04-A"]),
    "route_evidence": ("route_evidence", "route_evidence() — 근거로 경로 고르기", F, "오류를 먼저 확인한다. 근거가 충분하면 generate, 아니면 abstain을 고른다.",
                       "State", "다음 Node 이름", "retrieve 뒤", [ROUTER, EDGE_B], ["STEP 03", "STEP 04-A"]),
    "generate": ("generate", "generate — 생성 Node", F, "답변 함수를 부르고 초안을 State에 넣는다. 실패한 시도도 1회로 센다.",
                 "selected, fault", "draft, model_calls", ROUTED, [GRAPH], ["STEP 02"]),
    "answer_model": ("answer_model", "answer_model() — 규칙 답변 함수", F, "고른 근거에서 값을 꺼내는 규칙 함수다. 실제 LLM이 아니다.",
                     "고른 근거", "답, 인용", "generate Node 안", [ANSWER], ["STEP 04-A"]),
    "route_draft": ("route_draft", "route_draft() — 생성이 실패했나", F, "오류면 close_turn, 아니면 validate를 고른다.",
                    "State", "다음 Node 이름", "generate 뒤", [ROUTER, EDGE_B], ["STEP 04-A"]),
    "validate": ("validate", "validate — 검증 Node", F, "초안의 인용이 고른 근거 안에 있는지 확인한다.",
                 "selected, draft", "answer, sources, status", ROUTED, [GRAPH], ["STEP 02"]),
    "abstain": ("abstain", "abstain — 보류 Node", F, "모델을 부르지 않고 보류 문장과 사유를 남긴다.",
                "evidence_status", "ABSTAINED와 사유", ROUTED, [EDGE_B], ["STEP 02"]),
    "failed": ("failed", "failed() — 예외를 ERROR 상태로", F, "예외를 State의 status·code로 바꾼다. 보류로 바꾸지 않는다.",
               "Node 이름, 예외", "ERROR 상태 dict", "Node에서 예외가 났을 때", [GRAPH], ["STEP 03"]),
    "close_turn": ("close_turn", "close_turn — 턴 마무리", F, "턴 요약과 인용한 출처를 이력에 남긴다. 오류로 끝난 턴도 거친다.",
                   "question, status, sources", "turns, source_history", "항상 마지막 Node", [TURN], ["STEP 10", "STEP 12"]),
    "query_state": ("QueryState", "QueryState — 질의 State", K, "턴 안에서만 쓰는 값과 Thread 전체에 남길 값(turns, source_history)이 함께 있다.",
                    "Node가 돌려준 dict", "합쳐진 State", "항상", [TURN, CKPT], ["STEP 12"]),
    "result_of": ("result_of", "result_of() — 내보낼 값 고르기", F, "최종 State에서 결과 키 7개와 실행 기록만 고른다.",
                  "최종 State", "결과 dict", "항상", [GRAPH], ["STEP 04-A"]),
    "threads": ("Threads", "Threads — 소유자 확인", K, "thread_id의 주인이 맞는지 실행 전에 확인한다. 합성 이름 비교이며 로그인이 아니다.",
                "owner, thread", "실행 설정 또는 THREAD_ACCESS_DENIED", "저장을 켠 실행", [OWNER, THREAD], ["STEP 07"]),
    "chat": ("ChatSessions", "ChatSessions — 여러 턴 대화", K, "InMemorySaver를 붙인 그래프를 Thread별로 실행하고 저장된 상태를 읽는다.",
             "owner, thread, question", "턴 결과, 저장된 상태", "chat · threads · history · restart", [CKPT, THREAD], ["STEP 06", "STEP 10"]),
    "chat_demo": ("chat_demo", "chat_demo() — 한 Thread에서 여러 질문", F, "같은 Thread에서 질문을 차례로 실행하고 남은 기록을 보여 준다.",
                  "질문 여러 개", "턴별 결과와 이력", "chat", [TURN, THREAD], ["STEP 09-A", "STEP 10"]),
    "run_index": ("run_index", "run_index() — 시작 · 대기 · 재개", F, "한 프로세스 안에서 작업을 시작하고, 기다리는 동안의 변화를 흉내 낸 뒤 재개한다.",
                  "scenario, decision, owner", "대기 상태, 응답, 최종 상태", "index · matrix", [INDEXING], ["STEP 13"]),
    "jobs": ("IndexJobs", "IndexJobs — 작업 시작과 재개", K, "소유자, 기다리는 작업인지, 결정이 True/False인지를 확인한 뒤 재개한다.",
             "owner, thread, decision", "작업 상태 또는 거부 사유", "항상", [APPROVAL, OWNER], ["STEP 14", "STEP 15"]),
    "build_index_graph": ("build_index_graph", "build_index_graph() — 승인 그래프 만들기", F, "Node 7개를 잇고 InMemorySaver로 compile한다. saver가 없으면 멈췄다가 이어 갈 수 없다.",
                          "World, saver", "실행 가능한 그래프", "작업 묶음마다 1회", [EDGE_B, CKPT], ["STEP 13"]),
    "check_file": ("check_file", "check_file — 같은 파일인가", F, "이미 활성화한 내용이면 중복으로 끝낸다.", "파일 지문", "RUNNING 또는 DUPLICATE", "항상 첫 Node", [INDEXING], ["STEP 15-A"]),
    "load": ("load", "load — 본문 읽기", F, "합성 파일의 쪽별 본문을 State에 넣는다.", "합성 파일", "pages", "중복이 아닐 때만 방문", [INDEXING], ["STEP 15-A"]),
    "split": ("split", "split — 문장으로 나누기", F, "마침표를 기준으로 본문을 나눈다.", "pages", "chunks", "본문을 읽었을 때만 방문", [INDEXING], ["STEP 14"]),
    "prepare_review": ("prepare_review", "prepare_review — 승인 요청 만들기", F, "요청 번호, 내용 지문, 만료 시각을 한 번만 만든다. review는 다시 실행되므로 거기서 만들지 않는다.",
                       "World의 지문과 시각", "request", "split 뒤", [APPROVAL], ["STEP 13", "STEP 15-A"]),
    "review": ("review", "review — 멈춤과 판정", F, "interrupt()로 멈춘다. 재개하면 첫 줄부터 다시 실행한다. 승인이면 만료, 내용 변경 순서로 확인하고 Command로 이동한다.",
               "request, 사람의 결정", "APPROVED 또는 REJECTED와 다음 Node", "prepare_review 뒤", [INTERRUPT, COMMAND, APPROVAL], ["STEP 13", "STEP 14", "STEP 15-A"]),
    "embed_store": ("embed_store", "embed_store — 임베딩과 저장", F, "승인된 뒤에만 실행된다. 임베딩은 교육용 숫자 두 개이고 저장소는 메모리다.",
                    "chunks", "stored", "승인했을 때만 방문", [INDEXING, APPROVAL], ["STEP 14"]),
    "verify": ("verify", "verify — 다시 세고 활성화", F, "저장소의 행 수를 다시 세어 맞을 때만 활성화한다.", "stored, 저장소", "ACTIVE 또는 VERIFY_FAILED", "저장한 뒤", [INDEXING], ["STEP 15-A"]),
    "world": ("World", "World — 파일 · 설정 · 시계 · 저장소", K, "그래프 밖의 것이다. 승인을 기다리는 동안 바뀔 수 있다. 실제 파일이나 DB가 아니다.",
              None, "파일, 설정, 시각, 저장된 행", "항상", [APPROVAL, INDEXING], ["STEP 15-A"]),
    "index_state": ("IndexState", "IndexState — 적재 State", K, "trace만 이어 붙이고 나머지는 덮어쓴다. 멈춘 동안 Checkpoint에 저장돼 있다.",
                    "Node가 돌려준 dict", "합쳐진 State", "항상", [CKPT], ["STEP 13"]),
    "compare_rows": ("compare_rows", "compare_rows() — 고정과 조건 비교", F, "질문 6개와 실패 3종을 두 그래프에 넣고 결과 키 7개와 방문한 Node 수를 비교한다.",
                     "질문과 실패 9건", "행 9개", "compare", [EQUAL], ["STEP 04-A"]),
    "fixed": ("build_fixed_graph", "build_fixed_graph() — 비교용 고정 그래프", F, "같은 처리 함수를 한 줄로 잇는다. 필요 없는 Node도 방문해 SKIPPED를 남긴다.",
              "없음", "실행 가능한 그래프", "compare", [GRAPH, EQUAL], ["STEP 04-A"]),
    "command_demo": ("command_demo", "command_demo() — Command와 고정 Edge", F, "Command가 있는 Node에 고정 Edge를 더하면 둘 다 실행되는 것을 보여 준다.",
                     "없음", "두 그래프의 방문 기록", "command", [COMMAND], ["STEP 04"]),
    "thread_demo": ("thread_demo", "thread_demo() — 남의 Thread 열기", F, "두 사람의 Thread를 만들고 남의 것과 없는 것을 열어 본다.",
                    "없음", "기록과 거부 응답", "threads", [OWNER, THREAD], ["STEP 07"]),
    "restart_demo": ("restart_demo", "restart_demo() — 저장소를 새로 만들면", F, "새 saver와 새 소유자 기록으로 프로그램을 다시 켠 상황을 흉내 낸다.",
                     "없음", "이전 기록 수와 새 상태", "restart", [CKPT], ["STEP 08"]),
    "matrix_rows": ("matrix_rows", "matrix_rows() — 기대값과 비교", F, "표의 입력을 실행하고 적어 둔 기대값과 비교한다.",
                    "매트릭스", "행별 PASS 또는 FAIL", "matrix · mutate", [MATRIX], ["STEP 15-B"]),
    "matrix": ("MATRIX", "MATRIX — 실패 매트릭스 20행", D, "질의 6행, 여러 턴 1행, Thread 2행, 적재 11행의 입력과 기대값. 과제에서 행을 추가한다.",
               None, "20행", "항상", [MATRIX], ["STEP 15-B"]),
    "mutate": ("mutate", "mutate() — 변이 시험", F, "규칙을 하나씩 일부러 망가뜨리고 매트릭스가 잡아내는지 본다.",
               "변이 목록", "KILLED 또는 SURVIVED", "mutate", [MUTATION], ["STEP 15-B"]),
    "mutants": ("MUTANTS", "MUTANTS — 변이 8종", D, "일부러 망가뜨릴 규칙 8개의 이름과 설명.", None, "8종", "mutate", [MUTATION], ["STEP 15-B"]),
}


def function_map():
    symbols, code = [], (ROOT / LAB_PATH).read_text(encoding="utf-8")
    for key, (name, display, kind, desc, gin, gout, cond, blocks, lesson) in SYMBOLS.items():
        start, end = locate(code, LAB_PATH, name)
        source = {"status": "PUBLIC_VERIFIED" if SOURCE_COMMIT else "PUBLIC_PENDING", "path": LAB_PATH, "start_line": start, "end_line": end}
        if SOURCE_COMMIT:
            source["url"] = f"{REPO_URL}/blob/{SOURCE_COMMIT}/{LAB_PATH}#L{start}-L{end}"
        symbols.append({
            "symbol_id": "sym.lab." + key, "name": name, "display_name": display, "kind": kind, "location": "OFFLINE_SCRIPT",
            "description": desc, "input": gin, "output": gout, "condition": cond, "modes": "FIXTURE", "block_ids": blocks,
            "lesson_ref": lesson, "chapter_role": "CURRENT", "source": source,
            "verification": {"status": "LOCAL_VERIFIED", "note": "공개 실습 파일을 로컬에서 실행해 출력과 위치를 확인했다(외부 호출 0)."}})
    return {**RELEASE, "symbols": symbols}


# ---------------------------------------------------------------- 실행 흐름: 노드와 연결선
B, P, X = "BROWSER", "BACKEND", "EXTERNAL"
OCC = {   # pipeline: [(id, symbol, lane, depth, label, note)] — 순서가 화면의 위아래 순서다
    "query": [
        ("q-cli", "main", B, 0, "명령 실행 — ask · chat", None),
        ("q-run", "run_query", P, 1, "run_query(question, fault)", "질문 하나만 실행한다. 저장하지 않는다."),
        ("q-chat", "chat_demo", P, 1, "chat_demo() — 한 Thread에서 두 질문", "화면의 단계는 둘째 질문의 결과다."),
        ("q-build", "build_query_graph", P, 1, "build_query_graph() → compile()", None),
        ("q-input", "turn_input", P, 2, "turn_input() — 실행 전 검사", None),
        ("q-owner", "threads", P, 2, "Threads.config() — 소유자 확인", "합성 이름 비교이며 로그인이 아니다."),
        ("q-open", "open_turn", P, 1, "Node: open_turn", None),
        ("q-route-question", "route_question", P, 2, "Router: route_question()", "다음 Node의 이름만 돌려준다."),
        ("q-retrieve", "retrieve", P, 1, "Node: retrieve", None),
        ("q-search", "search", P, 2, "search() — 검색과 근거 판정", None),
        ("q-docs", "docs", X, 2, "DOCS — 합성 문서 4건", None),
        ("q-route-evidence", "route_evidence", P, 2, "Router: route_evidence()", "오류를 먼저 확인한다."),
        ("q-generate", "generate", P, 1, "Node: generate", None),
        ("q-model", "answer_model", P, 2, "answer_model() — 규칙 답변 함수", "실제 LLM이 아니다."),
        ("q-route-draft", "route_draft", P, 2, "Router: route_draft()", None),
        ("q-validate", "validate", P, 1, "Node: validate", None),
        ("q-abstain", "abstain", P, 1, "Node: abstain", None),
        ("q-failed", "failed", P, 2, "failed() — 예외를 ERROR로", None),
        ("q-close", "close_turn", P, 1, "Node: close_turn", None),
        ("q-state", "query_state", X, 1, "QueryState — 합쳐진 State", "chat에서는 단계마다 Checkpoint로 저장된다. trace는 Node마다 함께 바뀐다."),
        ("q-output", "result_of", P, 1, "END — 내보낼 값 고르기", None),
        ("q-print", "main", B, 0, "결과 출력", None)],
    "indexing": [
        ("i-cli", "main", B, 0, "명령 실행 — index", None),
        ("i-run", "run_index", P, 1, "run_index(scenario, decision)", None),
        ("i-build", "build_index_graph", P, 2, "build_index_graph() → compile(saver)", "IndexJobs를 만들 때 실행된다."),
        ("i-jobs", "jobs", P, 1, "IndexJobs.start() — 작업 시작", None),
        ("i-check", "check_file", P, 1, "Node: check_file", None),
        ("i-world", "world", X, 2, "World — 파일 · 설정 · 시계 · 저장소", "그래프 밖에서 바뀔 수 있다."),
        ("i-load", "load", P, 1, "Node: load", None),
        ("i-split", "split", P, 1, "Node: split", None),
        ("i-prepare", "prepare_review", P, 1, "Node: prepare_review", None),
        ("i-review", "review", P, 1, "Node: review 1회째 — interrupt()", "여기서 멈춘다."),
        ("i-human", "main", B, 0, "사람의 결정", "실습에서는 명령 옵션으로 대신한다."),
        ("i-resume", "jobs", P, 1, "IndexJobs.resume() — 결정 확인", None),
        ("i-review2", "review", P, 1, "Node: review 2회째 — 판정", "첫 줄부터 다시 실행된다."),
        ("i-embed", "embed_store", P, 1, "Node: embed_store", None),
        ("i-verify", "verify", P, 1, "Node: verify", None),
        ("i-resume2", "jobs", P, 1, "IndexJobs.resume() — 둘째 요청", "같은 승인을 한 번 더 보낸 경우다."),
        ("i-state", "index_state", X, 1, "IndexState — 합쳐진 State", "단계가 끝날 때마다 Checkpoint로 저장된다. trace는 Node마다 함께 바뀐다."),
        ("i-print", "main", B, 0, "결과 출력", None)],
    "checks": [
        ("c-cli", "main", B, 0, "명령 실행 — 비교와 검증 명령", None),
        ("c-compare", "compare_rows", P, 1, "compare_rows() — 9건 비교", None),
        ("c-fixed", "fixed", P, 2, "build_fixed_graph() — 고정 그래프", None),
        ("c-cond", "build_query_graph", P, 2, "build_query_graph() — 조건 그래프", None),
        ("c-command", "command_demo", P, 1, "command_demo() — Command와 고정 Edge", None),
        ("c-threads", "thread_demo", P, 1, "thread_demo() — 남의 Thread 열기", None),
        ("c-restart", "restart_demo", P, 1, "restart_demo() — 새 저장소", None),
        ("c-chat", "chat", P, 2, "ChatSessions — 저장된 상태 읽기", None),
        ("c-owner", "threads", P, 2, "Threads.config() — 소유자 확인", None),
        ("c-mutate", "mutate", P, 1, "mutate() — 변이 시험", None),
        ("c-mutants", "mutants", X, 2, "MUTANTS — 변이 8종", None),
        ("c-matrix", "matrix_rows", P, 2, "matrix_rows() — 기대값과 비교", None),
        ("c-expected", "matrix", X, 2, "MATRIX — 20행", None),
        ("c-print", "main", B, 0, "결과 출력", None)],
}
CALL, DATA, COND, ERR, UPDATE, SHOW = "DIRECT_CALL", "DATA_TRANSFER", "CONDITIONAL", "ERROR", "STATE_UPDATE", "RENDER"
FIXED = "고정 Edge (add_edge)"
EDGES = [   # (id, kind, from, to, label, condition)
    ("qe-run", CALL, "q-cli", "q-run", "run_query()", "ask 명령"),
    ("qe-chat", CALL, "q-cli", "q-chat", "chat_demo()", "chat 명령"),
    ("qe-build", CALL, "q-run", "q-build", "build_query_graph()", None),
    ("qe-chat-build", CALL, "q-chat", "q-build", "build_query_graph(InMemorySaver())", None),
    ("qe-input", CALL, "q-run", "q-input", "turn_input()", None),
    ("qe-chat-input", CALL, "q-chat", "q-input", "turn_input()", None),
    ("qe-owner", CALL, "q-chat", "q-owner", "config(owner, thread)", None),
    ("qe-invalid", ERR, "q-input", "q-print", "ValueError → 종료 코드 2", "입력이 잘못됐을 때"),
    ("qe-compiled", DATA, "q-build", "q-open", "compile된 그래프", None),
    ("qe-invoke", CALL, "q-run", "q-open", "invoke(State) — START에서 시작", None),
    ("qe-chat-invoke", CALL, "q-chat", "q-open", "invoke(질문, thread_id) — 저장된 State에서 이어짐", None),
    ("qe-state-open", UPDATE, "q-open", "q-state", "턴을 시작할 때의 값", None),
    ("qe-router-q", CALL, "q-open", "q-route-question", "다음 Node 고르기", None),
    ("qe-to-retrieve", COND, "q-route-question", "q-retrieve", "조건 Edge → retrieve", "등록된 범위 밖 문장이 아닐 때"),
    ("qe-to-abstain-q", COND, "q-route-question", "q-abstain", "조건 Edge → abstain", "질문 전체가 범위 밖 문장과 같을 때"),
    ("qe-search", CALL, "q-retrieve", "q-search", "search()", None),
    ("qe-docs", DATA, "q-docs", "q-search", "합성 문서", None),
    ("qe-state-retrieve", UPDATE, "q-retrieve", "q-state", "hits 등", None),
    ("qe-fail-r", ERR, "q-retrieve", "q-failed", "예외 → failed()", "검색에서 예외가 났을 때"),
    ("qe-router-e", CALL, "q-retrieve", "q-route-evidence", "다음 Node 고르기", None),
    ("qe-to-generate", COND, "q-route-evidence", "q-generate", "조건 Edge → generate", "evidence_status가 SUFFICIENT일 때"),
    ("qe-to-abstain-e", COND, "q-route-evidence", "q-abstain", "조건 Edge → abstain", "근거가 충분하지 않을 때"),
    ("qe-to-close-e", COND, "q-route-evidence", "q-close", "조건 Edge → close_turn", "status가 ERROR일 때"),
    ("qe-model", CALL, "q-generate", "q-model", "answer_model()", None),
    ("qe-state-generate", UPDATE, "q-generate", "q-state", "draft 등", None),
    ("qe-fail-g", ERR, "q-generate", "q-failed", "예외 → failed()", "생성에서 예외가 났을 때"),
    ("qe-state-failed", UPDATE, "q-failed", "q-state", "status=ERROR", "예외가 났을 때"),
    ("qe-router-d", CALL, "q-generate", "q-route-draft", "다음 Node 고르기", None),
    ("qe-to-validate", COND, "q-route-draft", "q-validate", "조건 Edge → validate", "생성이 성공했을 때"),
    ("qe-to-close-d", COND, "q-route-draft", "q-close", "조건 Edge → close_turn", "status가 ERROR일 때"),
    ("qe-state-validate", UPDATE, "q-validate", "q-state", "answer 등", None),
    ("qe-validate-close", DATA, "q-validate", "q-close", FIXED, None),
    ("qe-state-abstain", UPDATE, "q-abstain", "q-state", "status=ABSTAINED", None),
    ("qe-abstain-close", DATA, "q-abstain", "q-close", FIXED, None),
    ("qe-state-close", UPDATE, "q-close", "q-state", "turns 등", None),
    ("qe-end", DATA, "q-close", "q-output", "고정 Edge → END", None),
    ("qe-output", DATA, "q-state", "q-output", "최종 State", None),
    ("qe-print", SHOW, "q-output", "q-print", "JSON 출력", None),
    ("ie-run", CALL, "i-cli", "i-run", "run_index()", None),
    ("ie-jobs", CALL, "i-run", "i-jobs", "start(owner, thread)", None),
    ("ie-build", CALL, "i-run", "i-build", "IndexJobs(world) → 그래프 만들기", None),
    ("ie-start", CALL, "i-jobs", "i-check", "invoke(State) — START에서 시작", None),
    ("ie-hash", DATA, "i-world", "i-check", "파일 지문", None),
    ("ie-state-check", UPDATE, "i-check", "i-state", "status", None),
    ("ie-to-load", COND, "i-check", "i-load", "조건 Edge → load", "중복이 아닐 때"),
    ("ie-dup-end", COND, "i-check", "i-print", "조건 Edge → END", "같은 파일이 이미 활성일 때"),
    ("ie-pages", DATA, "i-world", "i-load", "쪽별 본문", "본문을 읽었을 때"),
    ("ie-state-load", UPDATE, "i-load", "i-state", "pages", None),
    ("ie-to-split", COND, "i-load", "i-split", "조건 Edge → split", "본문을 읽었을 때"),
    ("ie-parse-end", COND, "i-load", "i-print", "조건 Edge → END", "본문을 읽지 못했을 때"),
    ("ie-state-split", UPDATE, "i-split", "i-state", "chunks", None),
    ("ie-to-prepare", DATA, "i-split", "i-prepare", FIXED, None),
    ("ie-mark", DATA, "i-world", "i-prepare", "지금의 지문과 시각", None),
    ("ie-state-prepare", UPDATE, "i-prepare", "i-state", "request 등", None),
    ("ie-to-review", DATA, "i-prepare", "i-review", FIXED, None),
    ("ie-interrupt", DATA, "i-review", "i-human", "interrupt(요청) — 멈추고 기다린다", None),
    ("ie-decision", CALL, "i-human", "i-resume", "결정 전달", None),
    ("ie-refused", ERR, "i-resume", "i-print", "재개 거부", "소유자·결정 값·대기 상태가 맞지 않을 때"),
    ("ie-resume", CALL, "i-resume", "i-review2", "Command(resume=결정)", "확인을 통과했을 때"),
    ("ie-recheck", DATA, "i-world", "i-review2", "지금 시각과 다시 만든 지문", "승인이고 만료 전일 때"),
    ("ie-clock", DATA, "i-world", "i-review2", "지금 시각", "승인이지만 만료됐을 때"),
    ("ie-state-review", UPDATE, "i-review2", "i-state", "승인 판정", None),
    ("ie-approved", COND, "i-review2", "i-embed", 'Command(goto="embed_store")', "승인했고 내용과 시각이 맞을 때"),
    ("ie-rejected", COND, "i-review2", "i-print", "Command(goto=END)", "거절 · 만료 · 내용 변경"),
    ("ie-write", UPDATE, "i-embed", "i-world", "행 저장", "승인한 뒤에만"),
    ("ie-state-embed", UPDATE, "i-embed", "i-state", "stored", None),
    ("ie-to-verify", DATA, "i-embed", "i-verify", FIXED, None),
    ("ie-recount", DATA, "i-world", "i-verify", "다시 센 행 수", None),
    ("ie-state-verify", UPDATE, "i-verify", "i-state", "최종 status", None),
    ("ie-again", CALL, "i-human", "i-resume2", "첫 실행이 END로 끝난 뒤 같은 승인을 한 번 더", "두 번 보냈을 때"),
    ("ie-refused-again", ERR, "i-resume2", "i-print", "둘째 요청 거부", "기다리는 작업이 없을 때"),
    ("ie-end", DATA, "i-verify", "i-print", "고정 Edge → END", None),
    ("ie-print", SHOW, "i-state", "i-print", "최종 상태 → JSON 출력", None),
    ("ce-compare", CALL, "c-cli", "c-compare", "compare_rows()", "compare 명령"),
    ("ce-fixed", CALL, "c-compare", "c-fixed", "고정 그래프로 실행", None),
    ("ce-cond", CALL, "c-compare", "c-cond", "조건 그래프로 실행", None),
    ("ce-compare-out", SHOW, "c-compare", "c-print", "행 9개와 합계", None),
    ("ce-command", CALL, "c-cli", "c-command", "command_demo()", "command 명령"),
    ("ce-command-out", SHOW, "c-command", "c-print", "두 방문 기록", None),
    ("ce-threads", CALL, "c-cli", "c-threads", "thread_demo()", "threads 명령"),
    ("ce-threads-chat", CALL, "c-threads", "c-chat", "ask() · state()", None),
    ("ce-history", CALL, "c-cli", "c-chat", "ask() → history()", "history 명령"),
    ("ce-restart", CALL, "c-cli", "c-restart", "restart_demo()", "restart 명령"),
    ("ce-restart-chat", CALL, "c-restart", "c-chat", "이전 것과 새것을 만든다", None),
    ("ce-owner", CALL, "c-chat", "c-owner", "config(owner, thread)", None),
    ("ce-threads-out", SHOW, "c-threads", "c-print", "기록과 거부 응답", None),
    ("ce-history-out", SHOW, "c-chat", "c-print", "Checkpoint 목록", "history 명령"),
    ("ce-restart-out", SHOW, "c-restart", "c-print", "새 상태", None),
    ("ce-mutate", CALL, "c-cli", "c-mutate", "mutate()", "mutate 명령"),
    ("ce-mutants", DATA, "c-mutants", "c-mutate", "변이 이름", None),
    ("ce-mutate-matrix", CALL, "c-mutate", "c-matrix", "변이마다 매트릭스 실행", None),
    ("ce-mutate-out", SHOW, "c-mutate", "c-print", "KILLED · SURVIVED", None),
    ("ce-matrix", CALL, "c-cli", "c-matrix", "matrix_rows()", "matrix 명령"),
    ("ce-expected", DATA, "c-expected", "c-matrix", "입력과 기대값", None),
    ("ce-matrix-out", SHOW, "c-matrix", "c-print", "행별 PASS · FAIL", None),
]
EDGE = {e[0]: e for e in EDGES}
LABEL = {o[0]: o[4] for rows in OCC.values() for o in rows}
LESSON = {o[0]: SYMBOLS[o[1]][8] for rows in OCC.values() for o in rows}
VERDICT = {"OK": "PASS", "REJECTED": "HOLD", "ERROR": "HOLD"}


# ---------------------------------------------------------------- 시나리오와 단계 결과
def run_order(pipe, edges):
    """(실행 순서로 늘어놓은 단계, 단계마다 다음에 실행되는 단계).
    데이터·State(오른쪽 줄)는 실행 순서가 없으므로 값을 건네받는 단계 바로 앞에 적는다."""
    data = {o[0] for o in OCC[pipe] if o[2] == X}
    visited = list(dict.fromkeys(end for e in edges for end in EDGE[e][2:4] if end not in data))
    receiver = {}
    for e in edges:
        if EDGE[e][2] in data:
            receiver.setdefault(EDGE[e][2], EDGE[e][3])
    following = {a: LABEL[b] for a, b in zip(visited, visited[1:])} | {visited[-1]: None} | {d: LABEL[to] for d, to in receiver.items()}
    return [o for v in visited for o in [*(d for d, to in receiver.items() if to == v), v]], following


def scenario(pipe, key, label, desc, edges, details, result, lesson, reproduce):
    """edges: 실제 실행 순서로 적은 연결선. details: {단계: (입력, 출력, 판정, 사유[, 표, ...])}. 둘의 단계가 같아야 한다."""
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
                "next": following[oid], "lesson_ref": LESSON[oid], "evidence": "LAB_OUTPUT"}
        if tables:
            step["tables"] = tables
        steps.append(step)
    return {"scenario_id": f"{pipe}.fixture.{key}", "scenario_key": key, "pipeline_id": pipe, "modes": ["FIXTURE"], "kind": "EXECUTION",
            "label": label, "description": desc, "edge_ids": list(edges), "occurrence_ids": order,
            "outcome": {"http_status": None, "result": result, "chain": "not_invoked (실제 모델 호출 0)"},
            "external_calls": dict.fromkeys(("db_connect", "db_query", "embedding_api", "chat_api", "trace_api"), 0),
            "lesson_ref": lesson, "reproduce": f"{CLI} {reproduce}", "step_details": steps}


def command_step(command, output):
    return command, output, "INFO", "명령 인자를 읽었다."


APPENDED = ("trace", "turns", "source_history")
INTERNAL = ("draft",)     # 값을 지우는 단계의 표에서는 뺀다(과제에서 직접 확인한다)
PARTIAL = "내부 필드 일부는 표에서 뺐다. 실습 파일을 실행해 직접 확인한다."


def merge(before, update):
    """LangGraph가 합치는 규칙을 그대로 적용한다: Reducer가 있는 키는 이어 붙이고, Overwrite는 바꾼다."""
    after = dict(before)
    for key, value in update.items():
        if isinstance(value, L.Overwrite):
            after[key] = value.value
        elif key in APPENDED:
            after[key] = before.get(key, []) + value
        else:
            after[key] = value
    return after


def mark_of(update):
    trace = update["trace"]
    return (trace.value if isinstance(trace, L.Overwrite) else trace)[0].split(":")[1]


def change_table(before, update, after):
    def rule(key):
        return "바꾸기 (Overwrite)" if isinstance(update[key], L.Overwrite) else "이어 붙이기 (Reducer)" if key in APPENDED else "덮어쓰기"
    shown = [key for key in sorted(update) if not (key in INTERNAL and update[key] is None)]
    rows = [[key, text(before[key]) if key in before else "(아직 없음)", text(after[key]), rule(key)] for key in shown]
    return table("State 변경: 실행 전 → 후", ["키", "전", "후", "합치는 규칙"], rows, PARTIAL if len(shown) < len(update) else None,
                 highlight=[i for i, r in enumerate(rows) if r[3] != "덮어쓰기"])


def trace_table(steps):
    return table("Node별 실행 기록", ["순서", "Node", "기록", "State의 trace"],
                 [[n, node, mark_of(update), ids(after["trace"])] for n, (node, _b, update, after) in enumerate(steps, 1)])


QUERY_OCC = {"open_turn": "q-open", "retrieve": "q-retrieve", "generate": "q-generate", "validate": "q-validate",
             "abstain": "q-abstain", "close_turn": "q-close"}
READS = {"open_turn": (), "retrieve": ("question",), "generate": ("selected",), "validate": ("selected", "draft"),
         "abstain": ("question", "evidence_status"), "close_turn": ("question", "status", "sources")}
NODE_REASON = {"open_turn": "이전 턴의 값을 비우고 새 턴을 시작한다.", "retrieve": "후보와 근거 상태를 State에 넣었다.",
               "generate": "답변 함수를 불러 초안을 만들었다.", "validate": "인용이 고른 근거 안에 있다.",
               "abstain": "모델을 부르지 않고 보류했다.", "close_turn": "턴 요약을 이력에 남겼다."}
WHY = {"SUFFICIENT": "질문 낱말을 모두 덮고 값이 하나인 근거가 있다.", "NO_EVIDENCE": "질문 낱말을 모두 덮는 후보가 없다.",
       "VALUE_NOT_FOUND": "관련 문서는 있지만 값이 적혀 있지 않다.", "AMBIGUOUS": "서로 다른 값이 있어 하나로 정할 수 없다."}


def stream_steps(graph, start, before, config):
    """stream(updates)으로 Node별 (이름, 전 State, 바뀐 값, 후 State)를 얻는다."""
    steps, state = [], before
    for chunk in graph.stream(start, config=config, stream_mode="updates"):
        for node, update in chunk.items():
            if node != "__interrupt__":
                old, state = state, merge(state, update)
                steps.append((node, old, update, state))
    return steps, state


def query_scenario(key, label, desc, question, fault="none", lesson=("STEP 04-A",), chat=None, reset=True):
    """chat: 먼저 실행할 첫 질문. 주면 같은 Thread의 둘째 턴을 보여 준다. reset=False면 초기화를 끈다."""
    given = L.turn_input(question, fault)
    if not reset:
        L.MUTANT.add("no_reset")
    try:
        if chat:
            session = L.ChatSessions()
            session.open("kim", "t-1")
            session.ask("kim", "t-1", chat)
            before = {**session.state("kim", "t-1"), **given}
            steps, final = stream_steps(session.graph, given, before, session.config("kim", "t-1"))
            out, saved = L.chat_demo([chat, question])["turns"][1], session.state("kim", "t-1")
            if {k: saved.get(k) for k in final} != final:
                raise SystemExit(f"{key}: 합친 State와 저장된 State가 다르다")
        else:
            before = {**given, **{k: [] for k in APPENDED}}
            steps, final = stream_steps(L.build_query_graph(), given, before, L.LIMIT)
            out = L.run_query(question, fault)
    finally:
        L.MUTANT.clear()
    if L.result_of(final) != out:
        raise SystemExit(f"{key}: stream과 실행 결과가 다르다")
    names, marks = [s[0] for s in steps], {s[0]: mark_of(s[2]) for s in steps}
    if chat:
        command = "chat" + ("" if reset else " --no-reset")
        edges = ["qe-chat", "qe-chat-build", "qe-chat-input", "qe-owner", "qe-compiled", "qe-chat-invoke"]
        d = {"q-chat": (f"첫 질문: {chat} / 둘째 질문: {question}", "같은 Thread t-1에서 차례로 실행", "INFO", "아래 단계는 둘째 질문의 결과다.",
                        table("둘째 턴이 시작될 때 저장돼 있던 값", ["키", "첫 턴이 남긴 값"],
                              [[k, text(before[k])] for k in sorted(before) if k not in given and k not in INTERNAL], PARTIAL)),
             "q-owner": ("kim · t-1", "실행 설정", "PASS", "Thread의 주인이 맞다. 이름 비교이며 로그인이 아니다.")}
    else:
        command = f'ask --question "{question}"' + (f" --fault {fault}" if fault != "none" else "")
        edges = ["qe-run", "qe-build", "qe-input", "qe-compiled", "qe-invoke"]
        d = {"q-run": (question, "invoke(State)", "INFO", "저장하지 않는 그래프로 질문 하나를 실행한다.")}
    d |= {"q-cli": command_step(command, "chat_demo()" if chat else "run_query()"),
          "q-build": ("Node 6개 · 조건 Edge 3곳", "compile된 그래프" + (" (InMemorySaver)" if chat else " (저장 없음)"), "INFO",
                      "Router가 고를 수 있는 Node를 목록으로 적어 둔다."),
          "q-input": (f"질문 {len(question)}자 · fault={fault}", "통과", "PASS", "그래프를 실행하기 전에 검사한다.")}
    for node, old, update, new in steps:
        mark = marks[node]
        kept = node == "open_turn" and not reset
        reason = ("초기화를 일부러 껐다. 이전 턴의 값이 그대로 남는다." if kept else "예외를 ERROR 상태로 기록했다." if mark == "ERROR" else
                  "고른 근거에 없는 인용이 있어 거부했다." if mark == "REJECTED" else
                  "State의 시작 값을 채운다." if node == "open_turn" and not chat else
                  "턴 요약과 인용한 출처를 이력에 남겼다." if node == "close_turn" and old["sources"] else NODE_REASON[node])
        d[QUERY_OCC[node]] = (text({k: old.get(k) for k in READS[node]}) if READS[node] else "저장돼 있던 State" if chat else "새 State", f"{node}:{mark}",
                              "HOLD" if node == "abstain" or kept else VERDICT[mark], reason, change_table(old, update, new))

    def picked(node):
        return f"다음 Node: {names[names.index(node) + 1]}"

    edges += ["qe-state-open", "qe-router-q"]
    d["q-route-question"] = (question, picked("open_turn"), "INFO",
                             "등록된 범위 밖 문장이 아니다. 검색한 뒤 근거로 판단한다." if "retrieve" in names else
                             "질문 전체가 등록된 범위 밖 문장과 같다. 검색하지 않는다.")
    if "retrieve" in names:
        edges += ["qe-to-retrieve", "qe-search"]
        if marks["retrieve"] == "ERROR":
            edges += ["qe-fail-r", "qe-state-failed", "qe-router-e", "qe-to-close-e"]
            d["q-search"] = (question, "예외 " + out["code"], "HOLD", "실패를 일부러 넣었다. 문서를 읽기 전에 멈췄다.")
            why = "오류를 먼저 확인했다. 근거 부족으로 바꾸지 않는다."
        else:
            status, terms, hits = final["evidence_status"], question.split(), final["hits"]
            edges += ["qe-docs", "qe-state-retrieve", "qe-router-e", "qe-to-generate" if status == "SUFFICIENT" else "qe-to-abstain-e"]
            rows = []
            for h in hits:
                value = L.VALUE.search(L.text_of(h))
                rows.append([h, "예" if all(t in L.text_of(h) for t in terms) else "아니요", value.group() if value else NONE])
            d["q-docs"] = ("문서 4건", "본문 4건", "INFO", "모두 합성 문서다.", table("합성 문서", ["id", "본문"], [[x["id"], x["text"]] for x in L.DOCS]))
            d["q-search"] = (f"낱말 {len(terms)}개", f"{status} · 후보 {ids(hits)} · 고른 근거 {ids(final['selected'])}",
                             "PASS" if status == "SUFFICIENT" else "HOLD", WHY[status],
                             table("후보별 확인", ["id", "질문 낱말을 모두 덮나", "값"], rows, None if rows else "후보가 없다."))
            why = "근거가 충분하다." if status == "SUFFICIENT" else "근거가 충분하지 않다. 모델을 부르지 않는다."
        d["q-route-evidence"] = (f"status={'ERROR' if marks['retrieve'] == 'ERROR' else 'RUNNING'} · evidence_status={text(final['evidence_status'])}",
                                 picked("retrieve"), "INFO", why)
    if "generate" in names:
        broken = marks["generate"] == "ERROR"
        edges += ["qe-model"] + (["qe-fail-g", "qe-state-failed", "qe-router-d", "qe-to-close-d"] if broken else
                                 ["qe-state-generate", "qe-router-d", "qe-to-validate"])
        made = None if broken else L.answer_model(final["selected"], fault)
        d["q-model"] = (ids(final["selected"]), "예외 " + out["code"] if broken else f"답 {made['answer']} · 인용 {ids(made['sources'])}",
                        "HOLD" if broken else "PASS",
                        "실패를 일부러 넣었다. 시도한 호출도 model_calls 1로 센다. 실제 LLM은 아니다." if broken else
                        "규칙 함수가 값을 꺼냈다. 실제 LLM이 아니다." + (" 일부러 없는 문서(FAKE-99)를 인용에 넣었다." if fault == "citation" else ""))
        d["q-route-draft"] = ("status=" + ("ERROR" if broken else "RUNNING"), picked("generate"), "INFO",
                              "생성이 실패했으므로 검증하지 않고 턴을 끝낸다." if broken else "초안이 있으므로 검증한다.")
    if "validate" in names:
        edges += ["qe-state-validate", "qe-validate-close"]
    if "abstain" in names:
        edges += (["qe-to-abstain-q"] if "retrieve" not in names else []) + ["qe-state-abstain", "qe-abstain-close"]
    edges += ["qe-state-close", "qe-end", "qe-output", "qe-print"]
    if out["status"] == "ERROR":
        d["q-failed"] = (out["code"], out["answer"], "HOLD", "예외를 밖으로 던지지 않고 ERROR 상태로 바꿨다.")
    d["q-state"] = ("Node가 돌려준 dict", f"status={final['status']} · trace {len(final['trace'])}개 · 턴 기록 {len(final['turns'])}개", "INFO",
                    "단계마다 Checkpoint로 저장된다." if chat else "이 명령은 저장하지 않는다.", trace_table(steps),
                    table("Thread 전체에 남길 값", ["키", "값"], [["turns", text([t["question"] + " → " + t["status"] for t in final["turns"]])],
                                                        ["source_history", text(final["source_history"])]]))
    d["q-output"] = (f"최종 State 키 {len(final)}개", f"결과 키 {len(L.RESULT_KEYS)}개와 trace", "INFO", "정해 둔 결과 키와 실행 기록만 고른다.")
    done = out["status"] == "COMPLETED"
    d["q-print"] = ("결과 dict", out["status"], "PASS" if done else "HOLD", "답과 출처를 출력했다." if done else "답하지 않고 사유를 남겼다.", result_table(out))
    result = (f"{out['status']} · 답 {out['answer']} · 인용 {ids(out['sources'])}" if done else
              f"{out['status']} · {out['code']} · 답변 함수 호출(model_calls) {out['model_calls'] or 0}")
    return scenario("query", key, label, desc, edges, d, f"{result} · 방문 {' → '.join(names)}", list(lesson), command)


def invalid_scenario():
    code = L.outcome(L.turn_input, " ")
    d = {"q-cli": command_step('ask --question " "', "run_query()"),
         "q-run": ("빈 질문", "그래프 만들기 → 입력 검사", "INFO", "그래프는 만들었지만 아직 실행하지 않았다."),
         "q-build": ("Node 6개 · 조건 Edge 3곳", "compile된 그래프 (저장 없음)", "INFO", "실행 전이다."),
         "q-input": ("빈칸 한 글자", code, "HOLD", "질문이 비어 있다. 어떤 Node도 실행되지 않는다."),
         "q-print": (code, "종료 코드 2", "HOLD", "오류를 출력하고 끝난다. 실행 기록도 없다.")}
    return scenario("query", "invalid-input", "잘못된 입력 — 그래프 실행 전에 막는다", "빈 질문은 그래프를 실행하기 전에 거부한다. 방문한 Node가 없다.",
                    ["qe-run", "qe-build", "qe-input", "qe-invalid"], d, f"종료 코드 2 · {code}", ["STEP 01-A"], 'ask --question " "')


INDEX_OCC = {"check_file": "i-check", "load": "i-load", "split": "i-split", "prepare_review": "i-prepare", "review": "i-review2",
             "embed_store": "i-embed", "verify": "i-verify"}
INDEX_READS = {"check_file": "파일 지문", "load": "쪽별 본문", "split": "pages", "prepare_review": "지금의 지문과 시각", "review": "request · 사람의 결정",
               "embed_store": "chunks", "verify": "stored · 저장소의 행 수"}
INDEX_REASON = {"check_file": "처음 보는 파일이다.", "load": "쪽별 본문을 읽었다.", "split": "문장으로 나눴다.",
                "prepare_review": "요청 번호, 지문, 만료 시각을 한 번만 만들었다.", "review": "결정이 True이고 만료 전이며 지문이 같다.",
                "embed_store": "승인된 뒤에 처음으로 임베딩과 저장을 했다.", "verify": "다시 센 행 수가 맞아 활성화했다."}
CODE_REASON = {"DUPLICATE": "같은 내용이 이미 활성 문서다. 사람에게 묻지 않고 끝낸다.", "PARSE_FAILED": "실패를 일부러 넣었다. 본문을 읽지 못했다. 사람에게 묻지 않고 끝낸다.",
               "REJECTED_BY_REVIEWER": "사람이 거절했다. 오류가 아니라 결정이다.", "APPROVAL_EXPIRED": "승인 버튼을 눌렀지만 만료 시각이 지났다.",
               "APPROVAL_STALE": "승인 버튼을 눌렀지만 기다리는 동안 내용이 바뀌었다.", "VERIFY_FAILED": "일부러 다시 센 수에서 1을 뺐다. 수가 달라 활성화하지 않았다."}
REFUSED = {"ValueError: DECISION_INVALID": 'True나 False가 아니다. "yes"는 승인이 아니며 작업은 계속 기다린다.',
           "PermissionError: THREAD_ACCESS_DENIED": "작업의 주인이 아니다. 작업은 계속 기다린다.",
           "ValueError: NO_PENDING_APPROVAL": "첫 승인으로 저장까지 끝났다. 기다리는 작업이 없어 거부한다. 다시 저장하지 않는다."}


def index_scenario(key, label, desc, name="none", decision=True, owner="kim", again=False, lesson=("STEP 15-A",)):
    out = L.run_index(name, decision, owner, again)
    # 같은 순서로 한 번 더 실행하며 Node별 값을 기록한다. 마지막에 run_index의 결과와 같은지 확인한다
    world = L.World()
    jobs = L.IndexJobs(world)
    if name == "duplicate":
        jobs.start("kim", "job-0")
        jobs.resume("kim", "job-0", True)
        world.calls.update(dict.fromkeys(world.calls, 0))
    jobs.open("kim", "job-1")
    config, start = jobs.config("kim", "job-1"), {"scenario": name, "trace": []}
    steps, state = stream_steps(jobs.graph, start, dict(start), config)
    waiting = jobs.view("kim", "job-1") if out["waiting"] else None
    first = (world.mark(), world.now)
    if name == "expired":
        world.now += L.TTL + 1
    elif name == "file_changed":
        world.pages[0] = world.pages[0].replace("8개", "9개")
    elif name == "config_changed":
        world.config["split"] = "page"
    resumed = bool(waiting) and type(decision) is bool and owner == "kim"
    if resumed:
        more, state = stream_steps(jobs.graph, L.Command(resume=decision), state, config)
        steps += more
    final, names = jobs.view("kim", "job-1"), [s[0] for s in steps]
    if final != out["final"]:
        raise SystemExit(f"{key}: stream과 run_index 결과가 다르다")
    word = {True: "approve", False: "reject"}.get(decision, decision)
    options = [("--scenario", name, "none"), ("--decision", word, "approve"), ("--owner", owner, "kim")]
    command = " ".join(["index", *(f"{a} {b}" for a, b, default in options if b != default), *(["--again"] if again else [])])
    edges = ["ie-run", "ie-build", "ie-jobs", "ie-start", "ie-hash", "ie-state-check"]
    d = {"i-cli": command_step(command, "run_index()"),
         "i-run": (f"scenario={name}", "시작 → 대기 → 재개" if waiting else "준비(job-0 저장) → 시작 → 끝" if name == "duplicate" else "시작 → 끝", "INFO", "먼저 job-0을 승인해 같은 파일을 저장해 두었다. 그때의 호출은 빼고 센다." if name == "duplicate" else
                   "메모리 저장이므로 한 프로세스 안에서 모두 실행한다."),
         "i-jobs": ("kim · job-1", (waiting or final)["status"], "INFO", "소유자를 기록하고 그래프를 시작했다."),
         "i-build": ("Node 7개", "compile된 그래프 (InMemorySaver)", "INFO", "saver가 없으면 멈췄다가 이어 갈 수 없다.")}
    for node, old, update, new in steps:
        mark, code = mark_of(update), update.get("code")
        d[INDEX_OCC[node]] = (INDEX_READS[node] + (" (읽기 전에 실패)" if code == "PARSE_FAILED" else ""), f"{node}:{mark}" + (f" · {code}" if code else ""),
                              VERDICT[mark], CODE_REASON[code] if code else INDEX_REASON[node], change_table(old, update, new))
    if "load" not in names:
        edges += ["ie-dup-end"]
    elif "split" not in names:
        edges += ["ie-to-load", "ie-state-load", "ie-parse-end"]
    else:
        edges += ["ie-to-load", "ie-pages", "ie-state-load", "ie-to-split", "ie-state-split", "ie-to-prepare", "ie-mark", "ie-state-prepare",
                  "ie-to-review", "ie-interrupt", "ie-decision"]
        d["i-review"] = (f"요청 {state['request']['id']} · 청크 {len(state['chunks'])}개", "멈춤 · next=review", "INFO",
                         "interrupt()에서 멈췄다. 아직 State를 갱신하지 않아 실행 기록에는 없다.",
                         table("기다리는 동안의 상태", ["항목", "값"], [["상태", waiting["status"]], ["다음 Node", ids(waiting["next"])],
                                                           ["임베딩 호출", waiting["embedding_calls"]], ["저장 횟수", waiting["writes"]]]))
        d["i-human"] = ("승인 요청", f"{owner}: {text(decision)}" + (" (두 번 보냄)" if again else ""), "INFO",
                        "본문은 보여 주지 않고 요청 번호, 청크 수, 만료 시각만 보여 준다.")
        answer = "accepted" if again else out["resume"]          # again이면 out["resume"]은 둘째 요청의 응답이다
        d["i-resume"] = (f"{owner} · job-1 · {text(decision)}", answer, "PASS" if answer == "accepted" else "HOLD",
                         REFUSED.get(answer, "주인이 맞고, 기다리는 작업이며, 결정이 True 또는 False다. 최종 판정은 review가 한다."))
    if resumed:
        expires = state["request"]["expires_at"]
        late = world.now > expires      # review()는 거절이면 아무것도, 만료면 지문을 확인하지 않는다
        edges += ["ie-resume"] + ([] if not decision else ["ie-clock"] if late else ["ie-recheck"]) + ["ie-state-review"]
        unread = "확인하지 않음 (거절)" if not decision else "확인하지 않음 (이미 만료)"
        clock = [first[1], world.now, f"만료 시각 {expires} " + ("지남" if late else "전")] if decision else [first[1], "-", unread]
        mark = [first[0], world.mark(), "같음" if first[0] == world.mark() else "다름"] if decision and not late else [first[0], "-", unread]
        d["i-review2"] += (table("다시 확인한 값", ["항목", "요청을 만들 때", "재개할 때", "판정"],
                                 [["시각(초)", *clock], ["내용 지문", *mark],
                                  ["review 실행 수", 1, final["review_runs"], "첫 줄부터 다시 실행"]]),)
        edges += (["ie-approved", "ie-write", "ie-state-embed", "ie-to-verify", "ie-recount", "ie-state-verify"] + ([] if again else ["ie-end"])
                  if "embed_store" in names else ["ie-rejected"])
    if again:
        edges += ["ie-again", "ie-refused-again"]
        d["i-resume2"] = (f"{owner} · job-1 · {text(decision)}", out["resume"], "HOLD", REFUSED[out["resume"]])
    elif out["resume"] in REFUSED:
        edges += ["ie-refused"]
    edges += ["ie-print"]
    changed = {"expired": "시각이 만료 뒤로 갔다", "file_changed": "파일 내용이 바뀌었다", "config_changed": "분할 설정이 바뀌었다"}.get(name, "바뀐 것 없음")
    d["i-world"] = (f"합성 파일 {len(L.PAGES)}쪽", f"기다리는 동안: {changed}" if waiting else "승인까지 가지 않음", "INFO",
                    "파일, 설정, 시계, 저장소는 그래프 밖에 있다. 실제 DB가 아니다.",
                    table("이 작업이 일으킨 호출", ["항목", "횟수"], [["임베딩 호출", final["embedding_calls"]], ["저장", final["writes"]]]))
    d["i-state"] = ("Node가 돌려준 dict", f"status={final['status']} · trace {len(final['trace'])}개", "INFO",
                    "멈춘 동안에도 Checkpoint에 남아 있다." if waiting else "단계가 끝날 때마다 Checkpoint로 저장된다.", trace_table(steps))
    ok = final["status"] == "ACTIVE"
    suffix = f" · {final['code']}" if final["code"] else ""
    d["i-print"] = ("최종 상태와 응답", final["status"] + suffix, "PASS" if ok else "HOLD",
                    "승인한 내용 그대로 한 번 저장하고 활성화했다." if ok else "계속 기다린다. 작업이 사라지지 않는다." if final["next"] else "이 작업은 문서를 활성화하지 않았다.",
                    result_table({"resume": out["resume"], **final}))
    result = f"{final['status']}{suffix} · 응답 {out['resume']} · 임베딩 {final['embedding_calls']} · 저장 {final['writes']}"
    return scenario("indexing", key, label, desc, edges, d, result, list(lesson), command)


def compare_scenario():
    rows = L.compare_rows()
    equal, total = sum(not r["diff"] for r in rows), len(rows)
    t = table("9건 비교", ["질문", "실패 주입", "상태", "고정: 방문", "고정: SKIPPED", "조건: 방문", "다른 값"],
              [[r["question"], r["fault"], r["status"], r["fixed_nodes"], r["skipped"], r["conditional_nodes"], ids(r["diff"])] for r in rows],
              highlight=[n for n, r in enumerate(rows) if r["diff"]])
    d = {"c-cli": command_step("compare", "compare_rows()"),
         "c-compare": ("질문 6개 + 실패 3종", f"{equal}/{total} 같음", "INFO", "다른 1건은 범위 밖 질문이다. 검색하지 않아 근거 상태가 비어 있다. 정해 둔 차이다.", t),
         "c-fixed": ("질문, fault", "결과와 trace", "INFO", "언제나 6개 Node를 방문하고 필요 없는 곳에 SKIPPED를 남긴다."),
         "c-cond": ("질문, fault", "결과와 trace", "INFO", "필요한 Node만 방문한다."),
         "c-print": ("행 9개", f"equal {equal} · total {total}", "INFO", "다른 행이 있으므로 종료 코드는 1이다.")}
    return scenario("checks", "compare", "고정 Edge와 조건 Edge 비교",
                    "같은 처리 함수를 두 방식으로 연결해 비교한다. 방문한 Node 수가 줄었다는 뜻이며 정확도가 올랐다는 뜻이 아니다.",
                    ["ce-compare", "ce-fixed", "ce-cond", "ce-compare-out"], d, f"{equal}/{total} 같음 · 정해 둔 차이 {total - equal}건", ["STEP 04-A"], "compare")


def command_scenario():
    out = L.command_demo()
    alone, both = ids(out["command_only"]), ids(out["command_plus_fixed_edge"])
    d = {"c-cli": command_step("command", "command_demo()"),
         "c-command": ('decide가 Command(goto="left")를 돌려준다', f"Command만: {alone} / 고정 Edge를 더하면: {both}", "INFO",
                       "고정 Edge는 goto를 취소하지 않는다. 둘 다 실행된다.",
                       table("방문 기록", ["그래프", "방문한 Node"], [["Command만", alone], ["고정 Edge decide → right 추가", both]])),
         "c-print": ("두 방문 기록", "JSON 출력", "INFO", "승인 Node에 고정 Edge가 남아 있으면 거절해도 저장이 실행될 수 있다.")}
    return scenario("checks", "command", "Command에 고정 Edge를 더하면", 'goto="left"는 "left로만 가라"가 아니라 "left로도 가라"다.',
                    ["ce-command", "ce-command-out"], d, f"Command만 {alone} · 고정 Edge 추가 {both}", ["STEP 04"], "command")


def threads_scenario():
    out = L.thread_demo()
    denied = out["lee_opens_t-1"]
    d = {"c-cli": command_step("threads", "thread_demo()"),
         "c-threads": ("kim: t-1 · lee: t-2", "각자 자기 기록만 본다", "PASS", "두 Thread의 State가 나뉘어 있다.",
                       table("Thread별 질문 기록", ["주인", "기록"], [["kim", ids(out["kim"])], ["lee", ids(out["lee"])]])),
         "c-chat": ("ask · state", "저장된 State", "INFO", "thread_id로 저장된 State를 찾는다."),
         "c-owner": ("lee가 t-1과 t-9를 연다", denied, "HOLD", "남의 것과 없는 것에 같은 답을 준다. 번호가 있는지도 알려 주지 않는다.",
                     table("여는 요청", ["누가", "Thread", "응답"], [["lee", "t-1 (kim의 것)", denied], ["lee", "t-9 (없는 번호)", out["lee_opens_unknown"]]])),
         "c-print": ("기록과 응답", "JSON 출력", "INFO", "합성 이름 비교다. 실제 로그인이 아니다.")}
    return scenario("checks", "threads", "남의 Thread 열기 — 같은 답으로 거부",
                    "thread_id를 알아도 주인이 아니면 열 수 없다. 없는 번호와 응답이 같아 번호의 존재도 드러나지 않는다.",
                    ["ce-threads", "ce-threads-chat", "ce-owner", "ce-threads-out"], d, denied, ["STEP 07"], "threads")


def history_scenario():
    chat = L.ChatSessions()
    chat.open("kim", "t-1")
    chat.ask("kim", "t-1", L.Q_OK)
    rows = chat.history("kim", "t-1")
    d = {"c-cli": command_step("history", "ChatSessions"),
         "c-chat": (L.Q_OK, f"Checkpoint {len(rows)}개", "PASS", "단계가 끝날 때마다 State를 저장했다.",
                    table("Checkpoint (최신순)", ["step", "다음 Node", "상태"], [[r["step"], ids(r["next"]), r["status"] or NONE] for r in rows],
                          '"다음 Node"는 여기서 이어서 실행하면 갈 곳이다. 승인 대기는 이 값이 review인 채로 멈춘 상태다.')),
         "c-owner": ("kim · t-1", "실행 설정", "PASS", "주인이 맞다."),
         "c-print": ("Checkpoint 목록", f"{len(rows)}줄", "INFO", "저장된 값은 출력하지 않는다.")}
    return scenario("checks", "history", "Checkpoint 기록 읽기", "질문 하나가 남긴 Checkpoint를 최신순으로 읽는다. 아래에서 위로 읽으면 실행 순서다.",
                    ["ce-history", "ce-owner", "ce-history-out"], d, f"Checkpoint {len(rows)}개", ["STEP 06"], "history")


def restart_scenario():
    out = L.restart_demo()
    d = {"c-cli": command_step("restart", "restart_demo()"),
         "c-restart": ("이전 저장소와 새 저장소", f"이전 {out['old_turns']}턴 · 새 State {text(out['new_state_after_open'])}", "INFO", "새 saver에는 이전 기록이 없다."),
         "c-chat": ("새 ChatSessions", "바로 열면 거부 · open() 뒤에는 빈 State", "INFO", "InMemorySaver는 프로세스 메모리에만 저장한다. 주인을 다시 등록해도 이전 기록은 없다."),
         "c-owner": ("kim · t-1 (새 객체)", out["new_before_open"], "HOLD", "소유자 기록도 사라져 원래 주인도 열 수 없다."),
         "c-print": ("결과", "JSON 출력", "INFO", '"재시작해도 이어진다"고 말하면 틀린다.')}
    return scenario("checks", "restart", "저장소를 새로 만들면 — 메모리 저장의 한계",
                    "프로그램을 다시 켠 상황을 새 saver로 흉내 낸다. 이전 상태와 소유자 기록이 모두 없다.",
                    ["ce-restart", "ce-restart-chat", "ce-owner", "ce-restart-out"], d, f"이전 {out['old_turns']}턴 · 새 저장소 0턴", ["STEP 08"], "restart")


ROWS = "질의 6 · 여러 턴 1 · Thread 2 · 적재 11"


def matrix_scenario():
    rows = L.matrix_rows()
    passed, total = sum(r["result"] == "PASS" for r in rows), len(rows)
    kind = {"query": "질의", "second": "여러 턴", "thread": "Thread", "index": "적재"}
    d = {"c-cli": command_step("matrix", "matrix_rows()"),
         "c-expected": (ROWS, f"{len(L.MATRIX)}행", "INFO", "과제에서 행을 추가한다."),
         "c-matrix": (f"{total}행", f"{passed}/{total} PASS", "PASS" if passed == total else "HOLD", "행마다 기대값과 비교했다.",
                      table("실패 매트릭스", ["행", "종류", "상태", "판정"], [[r["id"], kind[r["kind"]], r["status"], r["result"]] for r in rows])),
         "c-print": ("행별 결과", f"passed {passed} · total {total}", "PASS", "종료 코드 0.")}
    return scenario("checks", "matrix", "실패 매트릭스 — 기대값과 비교", "실행 전에 적어 둔 기대값과 실제 결과를 비교한다. 한 행이라도 다르면 종료 코드 1로 끝난다.",
                    ["ce-matrix", "ce-expected", "ce-matrix-out"], d, f"{passed}/{total} PASS", ["STEP 15-B"], "matrix")


def mutation_scenario():
    rows = L.mutate()
    killed, total = sum(r["result"] == "KILLED" for r in rows), len(rows)
    d = {"c-cli": command_step("mutate", "mutate()"),
         "c-mutants": ("이름과 설명", f"{total}종", "INFO", "평소에는 모두 꺼져 있다."),
         "c-expected": (ROWS, f"{len(L.MATRIX)}행", "INFO", "변이마다 같은 매트릭스를 쓴다."),
         "c-matrix": ("변이를 켠 코드", "FAIL 행 목록", "INFO", "FAIL이 하나라도 있으면 변이를 잡은 것이다."),
         "c-mutate": (f"변이 {total}종", f"{killed}/{total} 검출", "INFO", f"{total - killed}종은 살아남았다.",
                      table("변이별 결과", ["변이", "망가뜨린 규칙", "결과", "잡아낸 행"],
                            [[r["mutant"], r["description"], r["result"], ids(r["failed_rows"])] for r in rows],
                            highlight=[n for n, r in enumerate(rows) if r["result"] == "SURVIVED"])),
         "c-print": ("변이별 결과", f"killed {killed} · total {total}", "INFO", "살아남은 변이를 숨기지 않고 기록한다.")}
    return scenario("checks", "mutation", "변이 시험 — 규칙을 깨면 시험이 잡는가",
                    "규칙을 하나씩 일부러 망가뜨려 매트릭스가 잡아내는지 본다. 살아남은 변이는 시험이 빠졌거나 바꿔도 문제가 없는 경우다. 어느 쪽인지는 과제 4에서 조사한다.",
                    ["ce-mutate", "ce-mutants", "ce-mutate-matrix", "ce-expected", "ce-mutate-out"], d,
                    f"{killed}/{total} 검출 · {total - killed}종 생존", ["STEP 15-B", "21.6 과제 4"], "mutate")


def scenarios():
    ok, _ladder, no_value, no_doc, vague, odd = L.QUESTIONS
    return [
        query_scenario("normal", "정상 — 근거가 충분하다", "retrieve 뒤 Router가 generate를 고른다. abstain은 방문하지 않는다.", ok, lesson=("STEP 02", "STEP 04-A")),
        query_scenario("value-missing", "근거 부족 — 값이 없다", "소화기 문서는 찾았지만 수량이 적혀 있지 않다. Router가 abstain을 고르고 모델을 부르지 않는다.", no_value),
        query_scenario("no-evidence", "근거 부족 — 관련 문서가 없다", "질문 낱말을 모두 덮는 문서가 없다. Router가 abstain을 고른다.", no_doc),
        query_scenario("ambiguous", "근거 부족 — 보유인지 필요인지 모호하다", "보유 8개와 필요 10개가 모두 맞는다. 하나를 고르지 않고 abstain으로 간다.", vague),
        query_scenario("out-of-scope", "범위 밖 질문 — 검색하지 않는다", "질문 전체가 등록된 문장과 같아 검색을 건너뛴다. 방문한 Node가 3개뿐이다.", odd,
                       lesson=("STEP 02", "STEP 04-A")),
        query_scenario("retrieve-error", "검색 실패 — 보류로 바꾸지 않는다", "Router가 오류를 먼저 확인하고 바로 턴을 끝낸다. generate와 validate는 기록에도 없다.",
                       ok, "retrieve", ("STEP 03", "STEP 04-A")),
        query_scenario("generate-error", "생성 실패 — 검증하지 않고 끝낸다", "답변 함수에서 예외가 났다. 시도한 호출 1회는 model_calls에 그대로 센다.", ok, "generate"),
        query_scenario("fake-citation", "인용 조작 — 거부하고 보류", "답변 함수가 근거에 없는 문서(FAKE-99)를 인용했다. validate가 거부한다.", ok, "citation"),
        invalid_scenario(),
        query_scenario("second-turn", "둘째 턴 — 이전 값을 비운다", "같은 Thread에서 안전대 질문 다음에 날씨를 물었다. open_turn이 이전 턴의 값을 비워 섞이지 않는다.",
                       odd, lesson=("STEP 09-A", "STEP 10"), chat=ok),
        query_scenario("no-reset", "둘째 턴 — 초기화를 끄면",
                       "초기화를 일부러 껐다. 검색하지 않은 질문에 이전 턴의 근거와 호출 수가 붙는다. 상태만 보면 정상처럼 보인다.",
                       odd, lesson=("STEP 09-A",), chat=ok, reset=False),
        index_scenario("approve", "승인 — 이때 처음 저장한다", "review에서 멈출 때까지 임베딩과 저장은 0회다. 승인하면 review가 처음부터 다시 실행되고 저장으로 간다.",
                       lesson=("STEP 13", "STEP 14")),
        index_scenario("reject", "거절 — 저장하지 않고 끝낸다", "거절은 오류가 아니라 사람의 결정이다. 임베딩과 저장은 0회다.", decision=False, lesson=("STEP 14",)),
        index_scenario("decision-yes", '문자열 "yes" — 승인이 아니다', "True나 False가 아니면 재개하지 않는다. 작업은 계속 기다린다.", decision="yes", lesson=("STEP 15",)),
        index_scenario("other-owner", "다른 사람의 승인 — 거부", "작업의 주인이 아니면 재개할 수 없다. 작업은 계속 기다린다.", owner="lee", lesson=("STEP 15",)),
        index_scenario("again", "같은 승인을 두 번 — 저장은 한 번", "첫 승인으로 저장이 끝났다. 둘째 요청은 기다리는 작업이 없어 거부된다.", again=True, lesson=("STEP 15",)),
        index_scenario("expired", "만료된 승인 — 저장하지 않는다", "기다리는 동안 만료 시각이 지났다. 승인해도 저장하지 않는다.", "expired"),
        index_scenario("file-changed", "기다리는 동안 파일이 바뀌었다", "승인한 내용과 지금 내용의 지문이 다르다. 저장하지 않는다.", "file_changed"),
        index_scenario("config-changed", "기다리는 동안 분할 설정이 바뀌었다", "파일은 같지만 설정이 바뀌어 지문이 다르다. 저장하지 않는다.", "config_changed"),
        index_scenario("duplicate", "중복 파일 — 묻지 않고 끝낸다", "같은 내용이 이미 활성이다. 사람에게 승인을 묻지 않는다.", "duplicate"),
        index_scenario("parse-error", "본문 읽기 실패 — 묻지 않고 끝낸다", "읽지 못한 파일은 승인을 물을 필요가 없다.", "parse"),
        index_scenario("verify-mismatch", "저장 뒤 건수 불일치", "승인 뒤 저장했지만 다시 센 수가 다르다. 활성화하지 않는다.", "verify"),
        compare_scenario(), command_scenario(), threads_scenario(), history_scenario(), restart_scenario(), matrix_scenario(), mutation_scenario()]


def execution_flow():
    occurrences = [{"occurrence_id": oid, "pipeline_id": pipe, "symbol_id": "sym.lab." + sym, "lane": lane, "depth": depth, "order": n,
                    "label": label, "note": note, "executed_in_modes": ["FIXTURE"]}
                   for pipe, rows in OCC.items() for n, (oid, sym, lane, depth, label, note) in enumerate(rows, 1)]
    edges = [{"edge_id": i, "kind": k, "from": a, "to": b, "direction": "CALL", "label": label, "data": None, "condition": cond}
             for i, k, a, b, label, cond in EDGES]
    pipelines = [
        ("query", "A. Query Graph (조건 분기 · 여러 턴)", "MAIN", "normal",
         "근거 상태에 따라 다음 Node가 달라진다. 필요 없는 Node는 방문하지 않는다. 같은 Thread의 둘째 턴에서 이전 값이 섞이는지도 볼 수 있다."),
        ("indexing", "B. Indexing Graph (사람 승인 뒤 저장)", "MAIN", "approve",
         "review에서 멈추고 사람의 결정을 기다린다. 승인한 내용이 그대로일 때만 저장한다. 저장소는 메모리이며 실제 DB가 아니다."),
        ("checks", "C. 비교와 검증 (Thread · Checkpoint · 매트릭스)", "AUX", "compare",
         "고정 그래프와 비교하고, Thread와 Checkpoint가 어떻게 나뉘는지, 규칙을 깼을 때 시험이 잡아내는지 확인한다.")]
    return {**RELEASE, "modes": ["FIXTURE"], "default_mode": "FIXTURE",
            "lanes": [{"lane_id": B, "label": "A. 사람 (명령 · 승인 · 출력)"}, {"lane_id": P, "label": "B. 그래프 실행 (로컬 · 외부 호출 0)"},
                      {"lane_id": X, "label": "C. State · 합성 데이터"}],
            "pipelines": [dict(zip(("pipeline_id", "label", "kind", "default_scenario", "description"), p)) for p in pipelines],
            "occurrences": occurrences, "edges": edges, "scenarios": scenarios()}


def release():
    checks = [
        ("EXPLORER_BASELINE", "공개 실습 파일 실행", "PASS", "ch06_control_lab.py를 실제로 실행해 모든 시나리오의 단계 값을 만들었다. 같은 생성기를 다시 실행해 값이 같은지 시험한다."),
        ("EXPLORER_BASELINE", "소스 위치 고정", "PASS", "함수 위치는 공개 저장소의 Commit 하나에 고정한 GitHub 링크로 연결한다."),
        ("EXPLORER_BASELINE", "교수자 공개 지시", "PASS",
         "교수자가 Chapter 05에 이어 Chapter 06 작업을 진행하도록 지시했다(2026-12-17). 이 지시는 NOT_VERIFIED 항목을 검증 완료로 바꾸지 않는다."),
        ("RAG_OPERATION", "실제 모델 · Embedding · DB 실행", "NOT_VERIFIED", "실행하지 않았다. 답변은 규칙 함수가 만들고 저장소는 메모리다."),
        ("RAG_OPERATION", "영속 Checkpoint · 로그인", "NOT_VERIFIED", "InMemorySaver만 쓴다. 프로세스를 다시 시작한 뒤의 복구는 확인하지 않았다. 소유자는 합성 이름이다."),
        ("SEMANTIC", "답변 품질", "NOT_VERIFIED", "합성 문서 4건과 질문 6개의 결과를 실제 성능으로 해석하지 않는다."),
        ("PUBLICATION", "공개 범위 · 비밀정보 검사", "PASS", "비밀값, 내부 경로, 비공개 자료 패턴 0건(check_public_scope.py, 로컬 실행)."),
        ("PUBLICATION", "Explorer 브라우저 E2E", "PASS",
         "Chrome과 Edge에서 모든 시나리오와 Level 1·2·3, 좁은 화면, 독립 HTML을 확인했다. 콘솔 오류 0, 외부 요청 0(로컬 실행).")]
    return {**RELEASE, "title": "Chapter 06 — LangGraph 실행 제어: 조건 분기 · Checkpoint · 사람 승인", "release_status": "APPROVED",
            "public_source": {"repo": REPO, "commit": SOURCE_COMMIT or "0" * 40, "base_path": BASE, "approved": True},
            "public_lecture_ref": "Chapter 06 강의안 — Query Graph · Indexing Graph · 비교와 검증",
            "verification": [dict(zip(("axis", "item", "status", "note"), c)) for c in checks],
            "notes": "이 Explorer는 코드를 실행하지 않는 정적 시각화다. 단계 값은 공개 실습 파일을 미리 실행해 기록한 것이며, "
                     "사이트는 모델·Embedding·DB·LangSmith에 어떤 요청도 보내지 않는다."}


def change_summary():
    return {**RELEASE, "previous_release": None, "first_release": True, "added": [], "changed": [], "removed": [], "unchanged_count": 0,
            "id_aliases": {}, "evidence_status": "FIRST_RELEASE", "note": "Chapter 06 첫 공개본이다. 이전 Release와 비교할 대상이 없다."}


def main():
    stale = []
    OUT.mkdir(exist_ok=True)
    for name, obj in {"public_function_map.json": function_map(), "public_execution_flow.json": execution_flow(),
                      "public_release.json": release(), "public_change_summary.json": change_summary()}.items():
        out, body = OUT / name, json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        if "--check" not in sys.argv:
            out.write_text(body, encoding="utf-8", newline="\n")
        elif not out.is_file() or out.read_text(encoding="utf-8") != body:
            stale.append(name)
    print("CH06_DATA_STALE " + ", ".join(stale) if stale else "CH06_DATA_UP_TO_DATE")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
