"""Chapter 06 LangGraph 실행 제어·상태 관리 실습 (교육용 독립 예제).

표준 라이브러리 + langgraph만 쓴다. 외부 호출 0, 실제 모델 호출 0, DB 0.
모든 문서와 수치는 가상 현장의 교육용 합성 데이터다. 교수자 Reference를 단순화했으며 같은 코드가 아니다.
상태 저장은 InMemorySaver(프로세스 메모리)뿐이다. 소유자 이름은 합성 값이며 로그인이 아니다.
"""
import argparse
import hashlib
import json
import operator
import re
import sys
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Overwrite, interrupt

# ---- 합성 문서와 질문 [학생 변경 가능] ---------------------------------------------------------
DOCS = [
    {"id": "FALL-01", "text": "A동 안전대 실제 보유 수량은 8개이다."},
    {"id": "FALL-02", "text": "A동 안전대 필요 수량은 10개이다."},
    {"id": "LADDER-01", "text": "A동 사다리 점검 주기는 30일이다."},
    {"id": "FIRE-01", "text": "B동 소화기 수량은 관리대장에 따른다."},
]
QUESTIONS = ["A동 안전대 보유 수량", "A동 사다리 점검 주기", "B동 소화기 수량", "C동 크레인 정격 하중", "A동 안전대 수량",
             "오늘 날씨 어때"]
OUT_OF_SCOPE = {"오늘 날씨 어때", "안녕하세요"}        # 질문 전체가 같을 때만 검색을 생략한다
VALUE = re.compile(r"\d+(?:개|일|명|kg|m)")
ABSTAIN, REJECT, ERROR_ANSWER = "근거 부족으로 답변 보류", "근거 검증 실패로 보류", "실행 오류로 답변 보류"
FAULTS = ("none", "retrieve", "generate", "citation")
MUTANT = set()          # 변이 시험이 켜는 이름. 평소에는 비어 있다(mutate 명령만 사용)
LIMIT = {"recursion_limit": 20}


class InjectedFault(RuntimeError):
    """실패 주입으로 일으킨 예외."""


# ---- 처리 함수: 고정 그래프와 조건 그래프가 함께 쓴다 --------------------------------------------
def text_of(doc_id):
    return next(d["text"] for d in DOCS if d["id"] == doc_id)


def search(question, fault="none"):
    """낱말 겹침 검색 → 근거 충분성 판정. 반환: (후보, 근거 상태, 고른 근거)."""
    if fault == "retrieve":
        raise InjectedFault("RETRIEVE_FAILED")
    terms = question.split()
    scored = sorted((-sum(t in d["text"] for t in terms), d["id"]) for d in DOCS)
    hits = [doc_id for score, doc_id in scored if score < 0][:3]
    covering = [h for h in hits if all(t in text_of(h) for t in terms)]
    with_value = [h for h in covering if VALUE.search(text_of(h))]
    if not covering:
        return hits, "NO_EVIDENCE", []
    if not with_value:
        return hits, "VALUE_NOT_FOUND", []
    if len({VALUE.search(text_of(h)).group() for h in with_value}) > 1:
        return hits, "AMBIGUOUS", []
    return hits, "SUFFICIENT", with_value[:1]


def answer_model(selected, fault="none"):
    """규칙 '답변 모델'(실제 LLM 아님): 고른 근거에서 값과 인용을 만든다."""
    if fault == "generate":
        raise InjectedFault("GENERATE_FAILED")
    sources = list(selected) + (["FAKE-99"] if fault == "citation" else [])
    return {"answer": VALUE.search(text_of(selected[0])).group(), "sources": sources}


# ---- Query State와 Node --------------------------------------------------------------------
class QueryState(TypedDict, total=False):
    question: str            # 입력
    fault: str
    hits: list               # 현재 턴: open_turn이 비운다
    evidence_status: str
    selected: list
    draft: dict              # 내부 필드: 검토 전 답
    answer: str
    sources: list
    status: str
    code: str
    model_calls: int
    trace: Annotated[list, operator.add]            # 현재 턴의 실행 기록
    turns: Annotated[list, operator.add]            # Thread 전체: 턴 요약
    source_history: Annotated[list, operator.add]   # Thread 전체: 이전에 인용한 출처


def failed(node, exc):
    return {"status": "ERROR", "code": str(exc) if isinstance(exc, InjectedFault) else type(exc).__name__,
            "answer": ERROR_ANSWER, "sources": [], "trace": [node + ":ERROR"]}


def open_turn(s):
    """이전 턴의 값을 비운다. Reducer가 있는 trace는 []로는 비워지지 않아 Overwrite를 쓴다."""
    if "no_reset" in MUTANT:
        return {"trace": ["open_turn:OK"], "status": "RUNNING"}
    return {"hits": [], "evidence_status": None, "selected": [], "draft": None, "answer": None, "sources": [],
            "status": "RUNNING", "code": None, "model_calls": 0, "trace": Overwrite(["open_turn:OK"])}


def retrieve(s):
    try:
        hits, evidence, selected = search(s["question"], s["fault"])
    except Exception as exc:
        return failed("retrieve", exc)
    return {"hits": hits, "evidence_status": evidence, "selected": selected, "trace": ["retrieve:OK"]}


def abstain(s):
    code = "OUT_OF_SCOPE" if s["question"] in OUT_OF_SCOPE else s["evidence_status"]
    return {"status": "ABSTAINED", "code": code, "answer": ABSTAIN, "sources": [], "trace": ["abstain:OK"]}


def generate(s):
    try:
        draft = answer_model(s["selected"], s["fault"])
    except Exception as exc:
        return {**failed("generate", exc), "model_calls": 1}      # 실패한 시도도 1회로 센다
    return {"draft": draft, "model_calls": 1, "trace": ["generate:OK"]}


def validate(s):
    if any(x not in s["selected"] for x in s["draft"]["sources"]):
        return {"status": "ABSTAINED", "code": "CITATION_NOT_ALLOWED", "answer": REJECT, "sources": [],
                "trace": ["validate:REJECTED"]}
    return {"status": "COMPLETED", **s["draft"], "trace": ["validate:OK"]}


def close_turn(s):
    """오류로 끝난 턴도 거친다. 턴 요약과 출처 이력을 남기고 검토 전 답을 지운다."""
    out = {"turns": [{"question": s["question"], "status": s["status"], "sources": s["sources"]}],
           "source_history": s["sources"], "trace": ["close_turn:OK"]}
    return out if "keep_draft" in MUTANT else {**out, "draft": None}


# ---- Router: State를 읽고 다음 Node 이름만 돌려준다(State를 바꾸지 않는다) -------------------------
def route_question(s):
    return "abstain" if s["question"] in OUT_OF_SCOPE else "retrieve"


def route_evidence(s):
    if s["status"] == "ERROR" and "error_to_abstain" not in MUTANT:
        return "close_turn"
    return "generate" if s.get("evidence_status") == "SUFFICIENT" else "abstain"


def route_draft(s):
    return "close_turn" if s["status"] == "ERROR" else "validate"


def build_query_graph(saver=None):
    g = StateGraph(QueryState)
    for fn in (open_turn, retrieve, abstain, generate, validate, close_turn):
        g.add_node(fn.__name__, fn)
    g.add_edge(START, "open_turn")
    g.add_conditional_edges("open_turn", route_question, ["retrieve", "abstain"])
    g.add_conditional_edges("retrieve", route_evidence, ["generate", "abstain", "close_turn"])
    g.add_conditional_edges("generate", route_draft, ["validate", "close_turn"])
    g.add_edge("abstain", "close_turn")
    g.add_edge("validate", "close_turn")
    g.add_edge("close_turn", END)
    return g.compile(checkpointer=saver)


def build_fixed_graph():
    """Chapter 05 방식: 고정 Edge. 필요 없는 Node도 방문해 SKIPPED를 남긴다(비교용)."""
    def visit(name, fn, skip):
        return lambda s: {"trace": [name + ":SKIPPED"]} if skip(s) else fn(s)

    def stop(s):
        return s["status"] == "ERROR"

    g = StateGraph(QueryState)
    steps = [("open_turn", open_turn), ("retrieve", retrieve),
             ("generate", visit("generate", generate, lambda s: stop(s) or s["evidence_status"] != "SUFFICIENT")),
             ("validate", visit("validate", validate, lambda s: stop(s) or not s["draft"])),
             ("abstain", visit("abstain", abstain, lambda s: stop(s) or s["evidence_status"] == "SUFFICIENT")),
             ("close_turn", close_turn)]
    for name, fn in steps:
        g.add_node(name, fn)
    for a, b in zip([START] + [n for n, _ in steps], [n for n, _ in steps] + [END]):
        g.add_edge(a, b)
    return g.compile()


RESULT_KEYS = ("status", "code", "answer", "sources", "hits", "evidence_status", "model_calls")


def turn_input(question, fault="none"):
    if not isinstance(question, str) or not question.strip() or len(question) > 200:
        raise ValueError("QUESTION_INVALID")
    if fault not in FAULTS:
        raise ValueError("FAULT_NOT_SUPPORTED")
    return {"question": question, "fault": fault}


def result_of(s):
    return {**{k: s.get(k) for k in RESULT_KEYS}, "trace": s["trace"]}


def run_query(question, fault="none", graph=None):
    return result_of((graph or build_query_graph()).invoke(turn_input(question, fault), config=LIMIT))


def visited(trace):
    return [t.split(":")[0] for t in trace if not t.endswith(":SKIPPED")]


def compare_rows():
    fixed, rows = build_fixed_graph(), []
    cases = [(q, "none") for q in QUESTIONS] + [(QUESTIONS[0], f) for f in FAULTS[1:]]
    for question, fault in cases:
        a, b = run_query(question, fault, fixed), run_query(question, fault)
        diff = [k for k in RESULT_KEYS if a[k] != b[k]]
        rows.append({"question": question, "fault": fault, "status": b["status"], "diff": diff,
                     "fixed_nodes": len(a["trace"]), "conditional_nodes": len(b["trace"]),
                     "skipped": sum(t.endswith(":SKIPPED") for t in a["trace"])})
    return rows


# ---- Thread · Checkpoint · 소유자 확인 -------------------------------------------------------
class Threads:
    """thread_id → 소유자. 합성 이름을 비교할 뿐 로그인·토큰 확인이 아니다."""
    def __init__(self):
        self.owners = {}

    def open(self, owner, thread):
        if thread in self.owners:
            raise ValueError("THREAD_EXISTS")
        self.owners[thread] = owner

    def config(self, owner, thread):
        known = thread in self.owners if "no_owner_check" in MUTANT else self.owners.get(thread) == owner
        if not known:          # 없는 Thread와 남의 Thread에 같은 답을 준다
            raise PermissionError("THREAD_ACCESS_DENIED")
        return {"configurable": {"thread_id": thread}, **LIMIT}


class ChatSessions(Threads):
    def __init__(self):
        super().__init__()
        self.graph = build_query_graph(InMemorySaver())

    def ask(self, owner, thread, question, fault="none"):
        return result_of(self.graph.invoke(turn_input(question, fault), config=self.config(owner, thread)))

    def state(self, owner, thread):
        return self.graph.get_state(self.config(owner, thread)).values

    def history(self, owner, thread):
        """checkpoint 목록(최신순). 값 대신 다음 Node와 상태만 보인다."""
        return [{"step": c.metadata["step"], "next": list(c.next), "status": c.values.get("status")}
                for c in self.graph.get_state_history(self.config(owner, thread))]


def outcome(fn, *args):
    try:
        return fn(*args)
    except (PermissionError, ValueError) as exc:
        return type(exc).__name__ + ": " + str(exc)


def chat_demo(questions, fault="none"):
    chat = ChatSessions()
    chat.open("kim", "t-1")
    turns = [chat.ask("kim", "t-1", q, fault if i == 0 else "none") for i, q in enumerate(questions)]
    s = chat.state("kim", "t-1")
    return {"turns": turns, "turn_history": [t["question"] + " → " + t["status"] for t in s["turns"]],
            "source_history": s["source_history"], "draft_in_state": s["draft"]}


def thread_demo():
    chat = ChatSessions()
    chat.open("kim", "t-1")
    chat.open("lee", "t-2")
    chat.ask("kim", "t-1", QUESTIONS[0])
    chat.ask("lee", "t-2", QUESTIONS[1])
    return {"kim": [t["question"] for t in chat.state("kim", "t-1")["turns"]],
            "lee": [t["question"] for t in chat.state("lee", "t-2")["turns"]],
            "lee_opens_t-1": outcome(chat.state, "lee", "t-1"),
            "lee_opens_unknown": outcome(chat.state, "lee", "t-9")}


def restart_demo():
    old = ChatSessions()
    old.open("kim", "t-1")
    old.ask("kim", "t-1", QUESTIONS[0])
    new = ChatSessions()                        # 새 프로세스를 흉내 낸다: saver와 소유자 기록이 모두 새것
    before = outcome(new.state, "kim", "t-1")
    new.open("kim", "t-1")
    return {"old_turns": len(old.state("kim", "t-1")["turns"]), "new_before_open": before,
            "new_state_after_open": new.state("kim", "t-1")}


# ---- Indexing: 승인 대기와 재개 ----------------------------------------------------------------
PAGES = ["A동 안전대 실제 보유 수량은 8개이다. A동 안전대 필요 수량은 10개이다.", "A동 사다리 점검 주기는 30일이다."]
SCENARIOS = ("none", "duplicate", "parse", "expired", "file_changed", "config_changed", "verify")
TTL = 600               # 승인 유효 시간(초)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


class World:
    """그래프 밖의 것: 파일, 분할 설정, 시계, 저장소. 승인을 기다리는 동안 바뀔 수 있다."""
    def __init__(self):
        self.pages, self.config, self.now = list(PAGES), {"split": "sentence"}, 1000
        self.rows, self.active = {}, set()
        self.calls = {"review_runs": 0, "embedding_calls": 0, "writes": 0}

    def mark(self):
        """지금의 파일과 설정을 다시 읽어 만든 지문. 이름이 아니라 내용에 묶는다."""
        return digest([self.pages, self.config])


class IndexState(TypedDict, total=False):
    scenario: str
    pages: list
    chunks: list
    request: dict            # 승인 요청: 번호·지문·만료 시각
    stored: int
    status: str
    code: str
    trace: Annotated[list, operator.add]


def build_index_graph(world, saver):
    def check_file(s):
        if digest(world.pages) in world.active:
            return {"status": "SKIPPED", "code": "DUPLICATE", "trace": ["check_file:REJECTED"]}
        return {"status": "RUNNING", "trace": ["check_file:OK"]}

    def load(s):
        if s["scenario"] == "parse":
            return {"status": "ERROR", "code": "PARSE_FAILED", "trace": ["load:ERROR"]}
        return {"pages": list(world.pages), "trace": ["load:OK"]}

    def split(s):
        chunks = [x.strip() + "." for page in s["pages"] for x in page.split(".") if x.strip()]
        return {"chunks": chunks, "trace": ["split:OK"]}

    def prepare_review(s):
        """요청 번호와 만료 시각은 여기서 한 번만 만든다. review는 재개할 때 다시 실행되기 때문이다."""
        if "write_before_review" in MUTANT:
            world.calls["embedding_calls"] += 1
        mark = world.mark()
        request = {"id": "REQ-" + mark[:6], "mark": mark, "expires_at": world.now + TTL}
        return {"request": request, "status": "WAITING_APPROVAL", "trace": ["prepare_review:OK"]}

    def review(s):
        world.calls["review_runs"] += 1          # interrupt 앞의 코드는 재개할 때 한 번 더 실행된다
        decision = interrupt({"request_id": s["request"]["id"], "chunks": len(s["chunks"]),
                              "expires_at": s["request"]["expires_at"]})
        approved = bool(decision) if "truthy_approval" in MUTANT else decision is True
        if not approved:
            status, code = "REJECTED", "REJECTED_BY_REVIEWER"
        elif world.now > s["request"]["expires_at"] and "no_expiry" not in MUTANT:
            status, code = "REJECTED", "APPROVAL_EXPIRED"
        elif world.mark() != s["request"]["mark"] and "no_recheck" not in MUTANT:
            status, code = "REJECTED", "APPROVAL_STALE"
        else:
            return Command(update={"status": "APPROVED", "trace": ["review:OK"]}, goto="embed_store")
        return Command(update={"status": status, "code": code, "trace": ["review:REJECTED"]}, goto=END)

    def embed_store(s):
        world.calls["embedding_calls"] += 1
        vectors = [[len(c), c.count(" ")] for c in s["chunks"]]       # 실제 임베딩이 아닌 두 숫자
        world.rows[digest(s["pages"])] = list(zip(s["chunks"], vectors))
        world.calls["writes"] += 1
        return {"stored": len(vectors), "trace": ["embed_store:OK"]}

    def verify(s):
        key = digest(s["pages"])
        recount = len(world.rows[key]) - (1 if s["scenario"] == "verify" else 0)
        if recount != s["stored"]:
            return {"status": "FAILED", "code": "VERIFY_FAILED", "trace": ["verify:REJECTED"]}
        world.active.add(key)
        return {"status": "ACTIVE", "trace": ["verify:OK"]}

    def go_on(next_node):
        return lambda s: next_node if s["status"] == "RUNNING" else END

    g = StateGraph(IndexState)
    for fn in (check_file, load, split, prepare_review, embed_store, verify):
        g.add_node(fn.__name__, fn)
    g.add_node("review", review, destinations=("embed_store", END))    # Command가 갈 수 있는 곳(그림용)
    g.add_edge(START, "check_file")
    g.add_conditional_edges("check_file", go_on("load"), ["load", END])
    g.add_conditional_edges("load", go_on("split"), ["split", END])
    g.add_edge("split", "prepare_review")
    g.add_edge("prepare_review", "review")
    g.add_edge("embed_store", "verify")
    g.add_edge("verify", END)
    return g.compile(checkpointer=saver)


class IndexJobs(Threads):
    def __init__(self, world):
        super().__init__()
        self.world, self.graph = world, build_index_graph(world, InMemorySaver())

    def view(self, owner, thread):
        s = self.graph.get_state(self.config(owner, thread))
        return {"status": s.values["status"], "code": s.values.get("code"), "next": list(s.next),
                "trace": s.values["trace"], **self.world.calls, "active": bool(self.world.active)}

    def start(self, owner, thread, scenario="none"):
        if scenario not in SCENARIOS:
            raise ValueError("SCENARIO_NOT_SUPPORTED")
        self.open(owner, thread)
        self.graph.invoke({"scenario": scenario, "trace": []}, config=self.config(owner, thread))
        return self.view(owner, thread)

    def resume(self, owner, thread, decision):
        cfg = self.config(owner, thread)
        if self.graph.get_state(cfg).next != ("review",):
            raise ValueError("NO_PENDING_APPROVAL")
        if type(decision) is not bool and "truthy_approval" not in MUTANT:
            raise ValueError("DECISION_INVALID")          # 문자열 "yes"는 승인이 아니다. 계속 기다린다
        self.graph.invoke(Command(resume=decision), config=cfg)
        return self.view(owner, thread)


def run_index(scenario="none", decision=True, owner="kim", again=False):
    """한 프로세스에서 시작 → 대기 → (그동안의 변화) → 재개까지 실행한다."""
    world = World()
    jobs = IndexJobs(world)
    if scenario == "duplicate":
        jobs.start("kim", "job-0")
        jobs.resume("kim", "job-0", True)
        world.calls.update(dict.fromkeys(world.calls, 0))     # 먼저 넣은 작업의 호출 수는 빼고 센다
    waiting = jobs.start("kim", "job-1", scenario)
    if scenario == "expired":
        world.now += TTL + 1
    elif scenario == "file_changed":
        world.pages[0] = world.pages[0].replace("8개", "9개")
    elif scenario == "config_changed":
        world.config["split"] = "page"
    if not waiting["next"]:
        return {"waiting": None, "resume": "not needed", "final": waiting}
    reply = outcome(jobs.resume, owner, "job-1", decision)
    if again and not isinstance(reply, str):
        reply = outcome(jobs.resume, owner, "job-1", decision)
    return {"waiting": {k: waiting[k] for k in ("status", "next", "embedding_calls", "writes")},
            "resume": reply if isinstance(reply, str) else "accepted", "final": jobs.view("kim", "job-1")}


# ---- Command와 고정 Edge를 함께 쓰면 ------------------------------------------------------------
def command_demo():
    class S(TypedDict, total=False):
        trace: Annotated[list, operator.add]

    def build(extra_edge):
        g = StateGraph(S)
        g.add_node("decide", lambda s: Command(update={"trace": ["decide"]}, goto="left"), destinations=("left",))
        g.add_node("left", lambda s: {"trace": ["left"]})
        g.add_node("right", lambda s: {"trace": ["right"]})
        g.add_edge(START, "decide")
        if extra_edge:
            g.add_edge("decide", "right")
        return g.compile()
    return {"command_only": build(False).invoke({"trace": []})["trace"],
            "command_plus_fixed_edge": sorted(build(True).invoke({"trace": []})["trace"])}


# ---- 실패 주입 매트릭스 [학생 변경 가능: 행 추가] -----------------------------------------------
Q_OK, Q_ODD = QUESTIONS[0], QUESTIONS[5]
MATRIX = [
    ("Q1", "query", (Q_OK,), {"status": "COMPLETED", "answer": "8개", "sources": ["FALL-01"], "model_calls": 1,
                              "visited": ["open_turn", "retrieve", "generate", "validate", "close_turn"]}),
    ("Q2", "query", (QUESTIONS[2],), {"status": "ABSTAINED", "code": "VALUE_NOT_FOUND", "model_calls": 0,
                                      "visited": ["open_turn", "retrieve", "abstain", "close_turn"]}),
    ("Q3", "query", (Q_ODD,), {"status": "ABSTAINED", "code": "OUT_OF_SCOPE", "hits": [],
                               "visited": ["open_turn", "abstain", "close_turn"]}),
    ("Q4", "query", (Q_OK, "retrieve"), {"status": "ERROR", "code": "RETRIEVE_FAILED", "model_calls": 0,
                                         "visited": ["open_turn", "retrieve", "close_turn"]}),
    ("Q5", "query", (Q_OK, "generate"), {"status": "ERROR", "code": "GENERATE_FAILED", "model_calls": 1,
                                         "visited": ["open_turn", "retrieve", "generate", "close_turn"]}),
    ("Q6", "query", (Q_OK, "citation"), {"status": "ABSTAINED", "code": "CITATION_NOT_ALLOWED", "sources": []}),
    ("T1", "second", (Q_OK, Q_ODD), {"hits": [], "sources": [], "evidence_status": None, "model_calls": 0,
                                     "visited": ["open_turn", "abstain", "close_turn"]}),
    ("T2", "thread", ("lee_opens_t-1",), {"value": "PermissionError: THREAD_ACCESS_DENIED"}),
    ("T3", "thread", ("lee_opens_unknown",), {"value": "PermissionError: THREAD_ACCESS_DENIED"}),
    ("I1", "index", ("none", True), {"status": "ACTIVE", "embedding_calls": 1, "writes": 1, "waiting_calls": 0,
                                     "active": True}),
    ("I2", "index", ("none", False), {"status": "REJECTED", "embedding_calls": 0, "writes": 0, "active": False}),
    ("I3", "index", ("none", "yes"), {"status": "WAITING_APPROVAL", "resume": "ValueError: DECISION_INVALID", "writes": 0}),
    ("I4", "index", ("none", True, "lee"), {"status": "WAITING_APPROVAL", "writes": 0,
                                            "resume": "PermissionError: THREAD_ACCESS_DENIED"}),
    ("I5", "index", ("none", True, "kim", True), {"resume": "ValueError: NO_PENDING_APPROVAL", "writes": 1}),
    ("I6", "index", ("duplicate",), {"status": "SKIPPED", "code": "DUPLICATE", "visited": ["check_file"], "writes": 0}),
    ("I7", "index", ("parse",), {"status": "ERROR", "visited": ["check_file", "load"], "writes": 0}),
    ("I8", "index", ("expired",), {"status": "REJECTED", "code": "APPROVAL_EXPIRED", "writes": 0}),
    ("I9", "index", ("file_changed",), {"status": "REJECTED", "code": "APPROVAL_STALE", "writes": 0}),
    ("I10", "index", ("config_changed",), {"status": "REJECTED", "code": "APPROVAL_STALE", "writes": 0}),
    ("I11", "index", ("verify",), {"status": "FAILED", "code": "VERIFY_FAILED", "writes": 1, "active": False}),
]


def observe(kind, args):
    if kind == "query":
        got = run_query(*args)
    elif kind == "second":
        got = chat_demo(list(args))["turns"][1]
    elif kind == "thread":
        value = thread_demo()[args[0]]
        return {"value": value if isinstance(value, str) else "OPENED", "status": "-"}
    else:
        r = run_index(*args)
        got = {**r["final"], "resume": r["resume"],
               "waiting_calls": r["waiting"] and r["waiting"]["embedding_calls"] + r["waiting"]["writes"]}
    return {**got, "visited": visited(got["trace"])}


def matrix_rows():
    rows = []
    for row_id, kind, args, expected in MATRIX:
        got = observe(kind, args)
        diff = sorted(k for k, v in expected.items() if got.get(k) != v)
        rows.append({"id": row_id, "kind": kind, "status": got["status"], "result": "FAIL" if diff else "PASS", "diff": diff})
    return rows


MUTANTS = {
    "no_reset": "open_turn이 이전 턴의 값을 비우지 않는다",
    "error_to_abstain": "검색 오류를 근거 부족 보류로 보낸다",
    "no_owner_check": "Thread 번호만 맞으면 소유자를 확인하지 않는다",
    "truthy_approval": "True가 아니어도 값이 있으면 승인으로 본다",
    "no_expiry": "승인 만료 시각을 확인하지 않는다",
    "no_recheck": "재개할 때 파일과 설정이 바뀌었는지 확인하지 않는다",
    "write_before_review": "승인 전에 임베딩을 부른다",
    "keep_draft": "턴이 끝나도 검토 전 답을 State에 남긴다",
}


def mutate():
    out = []
    for name, description in MUTANTS.items():
        MUTANT.add(name)
        try:
            rows = [r["id"] for r in matrix_rows() if r["result"] == "FAIL"]
        except Exception as exc:                  # 변이가 실행 자체를 깨도 '검출'로 본다
            rows = ["crash:" + type(exc).__name__]
        finally:
            MUTANT.clear()
        out.append({"mutant": name, "description": description, "result": "KILLED" if rows else "SURVIVED",
                    "failed_rows": rows})
    return out


def show(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def show_rows(rows, key, good, label):
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    count = sum(r[key] == good for r in rows)
    print(json.dumps({label: count, "total": len(rows)}))
    return count == len(rows)


def main(argv=None):
    p = argparse.ArgumentParser(prog="ch06_control_lab.py")
    p.add_argument("action", choices=["diagram", "ask", "stream", "compare", "command", "chat", "threads", "history",
                                      "restart", "index", "matrix", "mutate"])
    p.add_argument("--question", action="append", help="chat은 여러 번 쓸 수 있다")
    p.add_argument("--fault", default="none")
    p.add_argument("--graph", choices=["query", "fixed", "indexing"], default="query")
    p.add_argument("--decision", choices=["approve", "reject", "yes"], default="approve")
    p.add_argument("--scenario", default="none")
    p.add_argument("--owner", default="kim", help="승인하는 사람(합성 이름)")
    p.add_argument("--again", action="store_true", help="같은 승인을 한 번 더 보낸다")
    p.add_argument("--no-reset", action="store_true", help="chat에서 open_turn의 초기화를 끈다(문제 재현용)")
    a = p.parse_args(argv)
    question = (a.question or [Q_OK])[0]
    try:
        if a.action == "diagram":
            graph = {"query": build_query_graph, "fixed": build_fixed_graph,
                     "indexing": lambda: build_index_graph(World(), InMemorySaver())}[a.graph]()
            print(graph.get_graph().draw_mermaid())
        elif a.action == "ask":
            show(run_query(question, a.fault))
        elif a.action == "stream":
            for chunk in build_query_graph().stream(turn_input(question, a.fault), config=LIMIT, stream_mode="updates"):
                for node, update in chunk.items():
                    print(node + ": " + ",".join(sorted(update)))
        elif a.action == "compare":
            return 0 if show_rows([{**r, "equal": not r["diff"]} for r in compare_rows()], "equal", True, "equal") else 1
        elif a.action == "command":
            show(command_demo())
        elif a.action == "chat":
            MUTANT.update(["no_reset"] if a.no_reset else [])
            show(chat_demo(a.question or [Q_OK, Q_ODD], a.fault))
            MUTANT.clear()
        elif a.action == "threads":
            show(thread_demo())
        elif a.action == "history":
            chat = ChatSessions()
            chat.open("kim", "t-1")
            chat.ask("kim", "t-1", question, a.fault)
            for row in chat.history("kim", "t-1"):
                print(json.dumps(row, ensure_ascii=False))
        elif a.action == "restart":
            show(restart_demo())
        elif a.action == "index":
            show(run_index(a.scenario, {"approve": True, "reject": False, "yes": "yes"}[a.decision], a.owner, a.again))
        elif a.action == "matrix":
            return 0 if show_rows(matrix_rows(), "result", "PASS", "passed") else 1
        else:
            show_rows(mutate(), "result", "KILLED", "killed")
    except ValueError as exc:
        p.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
