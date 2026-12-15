"""자동 검사(check-step.ps1) 공통 설정.

- 메인 DB를 건드리지 않도록 같은 서버의 격리 DB `<메인 DB 이름>_test`를 쓴다(없으면 만든다).
- 시험 코퍼스는 합성 교육용 텍스트(data/fixtures/offline_corpus.json)다. PDF·API 키·외부 네트워크가 필요 없다.
- 모델은 대본(Fixture) 모델, 검색은 DB 키워드 검색이다. OPENAI_API_KEY를 비워 실수로 실제 호출이 일어나면 실패한다.
- 끝에 TODO별 PASS / FAIL / TODO(미구현) 표를 한국어로 출력한다.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_tmp = Path(tempfile.mkdtemp(prefix="ss01_check_"))
os.environ.pop("SS01_DATABASE_NAME", None)
os.environ["SS01_DATABASE_SUFFIX"] = "_test"
os.environ["SS01_WORKSPACE_ROOT"] = str(_tmp / "ws")
os.environ["SS01_OUTBOX_DIR"] = str(_tmp / "outbox")
os.environ["SS01_NOTIFICATIONS_DIR"] = str(_tmp / "notifications")
os.environ["SS01_NOTIFY_MODE"] = "preview"       # 시험은 외부 발송 없는 미리보기만 쓴다
for _k in ("SS01_RELAY_URL", "SS01_RELAY_TOKEN", "SS01_APPROVER_PIN", "SS01_APPROVAL_TTL_MINUTES",
           "SS01_COORDINATOR_MODEL", "SS01_RESEARCH_MODEL", "SS01_SAFETY_MODEL", "ANTHROPIC_API_KEY"):
    os.environ[_k] = ""                          # 빈 값으로 덮어 학생 .env 설정이 시험에 섞이지 않게 한다
os.environ["SS01_INBOX_WATCH"] = "0"
os.environ["SS01_AGENT_MODE"] = "live"          # 시험이 모델·검색기를 직접 끼운다(runs.set_factories)
os.environ["OPENAI_API_KEY"] = ""
os.environ["SS01_LANGSMITH_TRACING"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"

TODO_NAME = re.compile(r"test_todo_(\d)_(\d)")
ADV_KEY = "선택 심화 검사"     # tests/test_adv_*.py — 기본 실습 다음의 선택 확장
_results: dict[str, list[tuple[str, str, str]]] = {}


def pytest_configure(config):
    for n in range(1, 5):
        config.addinivalue_line("markers", f"step{n}: {n}교시 자동 검사")


@pytest.fixture(scope="session", autouse=True)
def test_database():
    from app.config import get_settings
    if not get_settings().database_url:
        pytest.exit("SS01_DATABASE_URL이 없습니다. .\\scripts\\setup.ps1 과 .\\scripts\\init-db.ps1 을 먼저 실행하세요.", returncode=2)
    import psycopg
    from app.cli.prepare_db import SETUP_FAIL, DatabaseSetupError, prepare
    try:
        prepare(fixture_corpus=True)
    except DatabaseSetupError as exc:          # 서버 꺼짐·접속 거부·생성 권한 없음 — 학생 코드 FAIL로 보이지 않게 멈춘다
        pytest.exit("시험 DB를 준비할 수 없습니다. " + SETUP_FAIL[exc.kind].format(db=exc.database), returncode=2)
    except psycopg.OperationalError as exc:
        pytest.exit(f"시험 DB에 연결할 수 없습니다({type(exc).__name__}). DB가 실행 중인지 확인하세요"
                    "(옵션 B: .\\scripts\\start-db-docker.ps1).", returncode=2)
    yield
    from app import db, runs
    runs.shutdown()
    db.close_pool()


@pytest.fixture()
def clean():
    """실행 데이터 초기화(코퍼스·프로필 유지)."""
    from app import runs, seed
    from app.cli.reset_runtime import reset
    # 앞 시험의 백그라운드 작업이 초기화 도중 기록하지 않게 먼저 끝낸다
    assert runs.drain(), "앞 시험의 백그라운드 작업이 120초 안에 끝나지 않았습니다"
    runs.set_factories(None, None)
    reset()
    seed.seed()
    yield
    runs.set_factories(None, None)


@pytest.fixture()
def fixture_agent(clean):
    """script를 지정해 오프라인 Agent(대본 모델 + 키워드 검색)를 쓰게 한다."""
    from app import runs
    from app.agents.fixture_model import ScriptedAgentModel
    from app.agents.offline import KeywordRetriever

    def use(script: str = "action", retriever=KeywordRetriever):
        runs.set_factories(lambda: ScriptedAgentModel(script=script), retriever)
    return use


def event(name: str, **overrides):
    from app.config import DATA_DIR
    from app.events import load_event_file
    e = load_event_file(DATA_DIR / "events" / name)
    return e.model_copy(update=overrides) if overrides else e


# ---------------------------------------------------------------- 결과 표
def _key(nodeid: str) -> str:
    m = TODO_NAME.search(nodeid)
    if m:
        return f"TODO {m.group(1)}-{m.group(2)}"
    return ADV_KEY if "test_adv_" in nodeid else "통합 검사"


def _reason(report) -> str:
    text = str(report.longrepr) if report.longrepr else ""
    m = re.search(r"\[TODO \d-\d\][^\n\"')]*", text)
    if m and ("NotImplementedError" in text or "미구현" in text):
        return "TODO", m.group(0).strip()
    last = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("E ")]
    return "FAIL", (last[0][2:].strip() if last else text.strip().splitlines()[-1] if text.strip() else "")[:220]


def pytest_runtest_logreport(report):
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        if report.outcome == "skipped":
            return
        state, why = ("PASS", "") if report.outcome == "passed" else _reason(report)
        key = _key(report.nodeid)
        if state == "TODO" and key.startswith("TODO ") and f"[{key}]" not in why:
            why = f"먼저 필요 → {why}"   # 이 검사는 앞 TODO의 코드도 쓴다. 앞 TODO부터 PASS로.
        _results.setdefault(key, []).append((report.nodeid.split("::")[-1], state, why))


def pytest_terminal_summary(terminalreporter):
    if not _results:
        return
    tr = terminalreporter
    tr.write_sep("=", "SS01 자동 검사 결과(TODO별)")
    all_ok = True
    for key in sorted(_results, key=lambda k: (k == ADV_KEY, k == "통합 검사", k)):
        rows = _results[key]
        states = {s for _, s, _ in rows}
        state = "PASS" if states == {"PASS"} else ("TODO" if "TODO" in states and "FAIL" not in states else "FAIL")
        all_ok &= state == "PASS"
        tr.write_line(f"  {state:<4}  {key:<10} ({sum(s == 'PASS' for _, s, _ in rows)}/{len(rows)} 통과)")
        for name, s, why in rows:
            if s != "PASS":
                tr.write_line(f"          - {name}: {why}")
    step = os.environ.get("SS01_CHECK_STEP", "")
    todo = os.environ.get("SS01_CHECK_TODO", "")
    label = f"TODO {todo}" if todo else (f"STEP {step}" if step else "자동 검사")
    tr.write_line(f"{label}: {'PASS' if all_ok else 'FAIL'}")
    if not all_ok:
        tr.write_line("  TODO = 아직 구현하지 않음(파일의 [TODO x-y] 안내를 따라 작성), FAIL = 구현했지만 결과가 다름(메시지 확인).")
        tr.write_line("  막히면: .\\scripts\\restore-checkpoint.ps1 -Checkpoint cp0N 으로 바뀔 파일을 확인한 뒤 -Apply")
        if ADV_KEY in _results:
            tr.write_line(f"  {ADV_KEY}: 기본 TODO 1-1~4-5가 모두 PASS인 뒤에 보는 선택 확장 검사입니다(기본 실습 통과 조건 아님).")
