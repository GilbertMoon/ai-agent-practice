"""SafetyMate 설정 로더.

읽는 순서(앞선 값이 우선)
1. 프로세스 환경변수
2. starter-kit/.env              — SS01 전용 값(DB URL 등). gitignored.
3. SS01_SHARED_ENV_FILE           — (선택) 다른 폴더의 공용 .env. 아래 SHARED_KEYS만 읽는다.

공용 .env의 DB_* 같은 다른 키는 읽지 않는다(다른 DB를 가리키는 값이 섞이지 않게 하기 위함).
비밀 값은 절대 출력하지 않는다. describe()는 설정 여부만 보여 준다.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values

APP_ROOT = Path(__file__).resolve().parents[2]          # starter-kit/
BACKEND_ROOT = APP_ROOT / "backend"
DATA_DIR = APP_ROOT / "data"
OUTPUTS_DIR = APP_ROOT / "outputs"

SHARED_KEYS = (
    "OPENAI_API_KEY", "CHAT_MODEL", "OPENAI_EMBEDDING_MODEL",
    "LANGSMITH_API_KEY", "LANGSMITH_ENDPOINT", "LANGSMITH_TRACING",
    "ANTHROPIC_API_KEY",              # (선택) 역할별 모델 실험에서 Claude를 고를 때만 필요
)
SCHEMA = "ss01_safetymate"            # migrations/*.sql과 같은 이름(체크포인터는 ss01_checkpoints)
SECRET_KEYS = ("OPENAI_API_KEY", "LANGSMITH_API_KEY", "SS01_DATABASE_URL", "SS01_PG_PASSWORD",
               "ANTHROPIC_API_KEY", "SS01_RELAY_TOKEN", "SS01_APPROVER_PIN")
ROLES = ("coordinator", "research", "safety")   # 역할별 모델 환경변수: SS01_<ROLE>_MODEL (없으면 CHAT_MODEL)


def _load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    local = APP_ROOT / ".env"
    # 빈 값·자리표시(<...>)는 설정하지 않은 것으로 본다(공용 .env나 환경변수 값을 덮어쓰지 않게).
    local_values = ({k: v for k, v in dotenv_values(local).items() if v and not v.strip().startswith("<")}
                    if local.exists() else {})
    shared_path = os.environ.get("SS01_SHARED_ENV_FILE") or local_values.get("SS01_SHARED_ENV_FILE")
    if shared_path:
        p = Path(shared_path)
        if not p.is_absolute():
            p = (APP_ROOT / p).resolve()
        if p.exists():
            shared = dotenv_values(p)
            values.update({k: v for k, v in shared.items() if k in SHARED_KEYS and v})
    values.update(local_values)
    values.update({k: v for k, v in os.environ.items() if k in SHARED_KEYS or k.startswith("SS01_")})
    return values


@dataclass(frozen=True)
class Settings:
    database_url: str
    openai_api_key: str
    chat_model: str
    embedding_model: str
    embedding_dim: int
    langsmith_api_key: str
    langsmith_endpoint: str
    langsmith_tracing: bool
    langsmith_project: str
    schema: str
    corpus_dir: Path
    workspace_root: Path
    outbox_dir: Path
    cors_origins: tuple[str, ...]
    agent_max_model_calls: int
    agent_max_tool_calls: int
    agent_max_wall_seconds: float
    agent_max_total_tokens: int
    agent_mode: str = "live"            # live | fixture(오프라인 스크립트 모델)
    fixture_script: str = "demo"
    fixture_delay: float = 0.0
    reasoning_effort: str = "low"
    inbox_watch: bool = True
    max_queued_runs: int = 10           # 전역 대기 큐 상한(초과 시 429) — 실행 단위 예산과 별도의 비용 보호
    sse_max_seconds: float = 900.0      # SSE 연결 1회 최대 유지 시간(클라이언트는 after=seq로 재연결)
    # ---- 승인 유효시간·알림(선택 확장) ----
    approval_ttl_minutes: int = 1440     # 승인 요청 유효시간(실습 기본 24시간). 서버 재시작·알림 재전송으로 연장되지 않는다.
    notify_mode: str = "preview"         # off | preview(외부 발송 없음, 기본) | relay(강사 중계 서버로 실제 Slack 게시)
    relay_url: str = ""                  # 강사가 알려 준 중계 서버 주소(웹훅 URL이 아니다)
    relay_token: str = ""                # 학생별 중계 인증 토큰(비밀값)
    app_public_url: str = "http://localhost:5173"   # 알림 링크에 쓰는 본인 PC의 웹 주소
    approver_pin: str = ""               # (선택) 승인·거절 POST에 요구하는 로컬 확인 PIN. 비우면 끈다.
    notifications_dir: Path = OUTPUTS_DIR / "notifications"
    # ---- 역할별 모델(선택 확장). 비우면 chat_model 하나로 모든 역할을 처리(기본 Luna 단일 구성) ----
    anthropic_api_key: str = ""
    coordinator_model: str = ""
    research_model: str = ""
    safety_model: str = ""

    @property
    def live_ready(self) -> bool:
        return bool(self.openai_api_key and self.chat_model and self.embedding_model)

    def role_model(self, role: str) -> str:
        """역할별 모델명. 설정이 없으면 CHAT_MODEL(기본 단일 모델)로 돌아간다."""
        return {"coordinator": self.coordinator_model, "research": self.research_model,
                "safety": self.safety_model}.get(role) or self.chat_model

    def describe(self) -> dict:
        """비밀 값 없이 설정 상태만 반환한다."""
        return {
            "database_url": "set" if self.database_url else "missing",
            "openai_api_key": "set" if self.openai_api_key else "missing",
            "chat_model": self.chat_model or "missing",
            "embedding_model": self.embedding_model or "missing",
            "embedding_dim": self.embedding_dim,
            "langsmith_api_key": "set" if self.langsmith_api_key else "missing",
            "langsmith_endpoint": self.langsmith_endpoint or "default",
            "langsmith_tracing": self.langsmith_tracing,
            "langsmith_project": self.langsmith_project,
            "schema": self.schema,
            "corpus_dir": str(self.corpus_dir),
            "approval_ttl_minutes": self.approval_ttl_minutes,
            "notify_mode": self.notify_mode,
            "relay_url": "set" if self.relay_url else "missing",
            "relay_token": "set" if self.relay_token else "missing",
            "approver_pin": "set" if self.approver_pin else "off",
            "role_models": {r: self.role_model(r) for r in ROLES},
            "anthropic_api_key": "set" if self.anthropic_api_key else "missing",
        }


def _kit_path(raw: str | None, default: Path) -> Path:
    """폴더 설정값. 상대 경로는 Kit 폴더 기준으로 푼다(스크립트가 backend 폴더에서 실행되므로)."""
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else (APP_ROOT / p)


TTL_DEFAULT_MINUTES = 1440
TTL_MAX_MINUTES = 525600            # 1년. 이보다 크면 DB 시각 계산이 넘칠 수 있어 상한으로 보정한다


NOTIFY_MODES = ("off", "preview", "relay")


def notify_mode_check(raw: str | None) -> tuple[str, str | None]:
    """알림 모드와 보정 안내. 없는 값(예: slack)은 외부 전송이 없는 preview로 바꾸고 안내를 돌려준다(조용히 넘어가지 않는다)."""
    text = "" if raw is None else str(raw).strip()
    if not text or text.lower() in NOTIFY_MODES:
        return text.lower() or "preview", None
    shown = f"'{text}'은(는)" if re.fullmatch(r"[A-Za-z_-]{1,12}", text) else "적힌 값은"   # 잘못 붙여 넣은 URL·토큰을 출력하지 않는다
    return "preview", f"{shown} 없는 모드여서 preview(미리보기, 외부 전송 없음)로 동작합니다"


def ttl_minutes_check(raw: str | None) -> tuple[int, str | None]:
    """승인 유효시간(분)과 보정 안내. 안내가 None이면 그대로 쓴 값이다(check-env가 WARN으로 보여 준다).

    - 비어 있으면 기본 1440분(안내 없음)
    - 정수가 아닌 숫자(0.5, 1e3)는 반올림한 정수 분으로, 1 미만은 1분으로, 상한 초과는 상한으로 보정한다
    - 숫자가 아니면 기본 1440분
    """
    text = "" if raw is None else str(raw).strip()
    if not text:
        return TTL_DEFAULT_MINUTES, None
    try:
        return _ttl_clamp(int(text), text)
    except ValueError:
        pass
    try:
        f = float(text)
    except ValueError:
        return TTL_DEFAULT_MINUTES, f"'{text}'은(는) 숫자가 아니어서 기본 {TTL_DEFAULT_MINUTES}분을 씁니다"
    if f != f or f in (float("inf"), float("-inf")):
        return TTL_DEFAULT_MINUTES, f"'{text}'은(는) 쓸 수 없는 값이어서 기본 {TTL_DEFAULT_MINUTES}분을 씁니다"
    n, note = _ttl_clamp(int(round(f)), text)
    return n, note or f"'{text}'은(는) 정수가 아니어서 {n}분으로 보정했습니다(분 단위 정수만 씁니다)"


def _ttl_clamp(n: int, text: str) -> tuple[int, str | None]:
    if n < 1:
        return 1, f"'{text}'은(는) 1분보다 작아서 최소 1분으로 보정했습니다"
    if n > TTL_MAX_MINUTES:
        return TTL_MAX_MINUTES, f"'{text}'은(는) 상한보다 커서 {TTL_MAX_MINUTES}분(1년)으로 보정했습니다"
    return n, None


def _ttl_minutes(raw: str | None) -> int:
    """승인 유효시간(분). 비었거나 숫자가 아니면 기본 1440분, 최소 1분(보정 규칙은 ttl_minutes_check)."""
    return ttl_minutes_check(raw)[0]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    v = _load_env()
    tracing = (v.get("SS01_LANGSMITH_TRACING") or v.get("LANGSMITH_TRACING") or "false").lower() == "true"
    url = v.get("SS01_DATABASE_URL", "")
    db_name = v.get("SS01_DATABASE_NAME", "")   # 격리 DB로 바꿀 때: 비밀번호를 명령줄에 쓰지 않도록 이름만 바꾼다
    suffix = v.get("SS01_DATABASE_SUFFIX", "")  # _offline(오프라인 데모) | _test(자동 검사): 메인 DB 이름 뒤에 붙인다
    main_name = url.split("?", 1)[0].rsplit("/", 1)[1] if url else ""
    if db_name and not re.fullmatch(r"ss01_[a-z0-9_]{1,30}", db_name):   # 접미사(_offline 등)를 붙일 여유를 둔다
        raise ValueError("SS01_DATABASE_NAME은 ss01_로 시작하는 소문자·숫자·_ 이름(ss01_ 뒤 30자 이하)이어야 합니다.")
    if db_name and db_name == main_name:
        raise ValueError("SS01_DATABASE_NAME은 실험용 DB 이름입니다. 메인 DB 이름(SS01_DATABASE_URL 끝)과 다르게 적으세요.")
    # 실험용 DB(SS01_DATABASE_NAME, 접미사 없음)를 쓰는 동안에는 작업공간·Outbox·알림 파일도 outputs\experiments\<이름>\에 둔다.
    # 그래야 실험 DB에서 -Reset을 해도 기본 실습의 파일(outputs\workspaces 등)이 지워지지 않는다.
    out_base = OUTPUTS_DIR / "experiments" / db_name if (db_name and not suffix) else OUTPUTS_DIR
    if url and suffix:
        if not re.fullmatch(r"_[a-z0-9_]{1,20}", suffix):
            raise ValueError("SS01_DATABASE_SUFFIX는 _offline 같은 소문자 접미사여야 합니다.")
        # 접미사는 '지금 쓰는 DB' 이름 뒤에 붙인다. .env에 실험용 SS01_DATABASE_NAME이 있어도
        # 오프라인 데모(_offline)·자동 검사(_test)는 그 DB가 아니라 따로 떨어진 DB를 쓴다.
        db_name = (db_name or url.split("?", 1)[0].rsplit("/", 1)[1]) + suffix
    if url and db_name:
        if not re.fullmatch(r"ss01_[a-z0-9_]{1,40}", db_name):
            raise ValueError("SS01_DATABASE_NAME은 ss01_로 시작하는 소문자 이름이어야 합니다.")
        base, sep, query = url.partition("?")
        url = base.rsplit("/", 1)[0] + "/" + db_name + sep + query
    return Settings(
        database_url=url,
        openai_api_key=v.get("OPENAI_API_KEY", ""),
        chat_model=v.get("SS01_CHAT_MODEL") or v.get("CHAT_MODEL", ""),
        embedding_model=v.get("SS01_EMBEDDING_MODEL") or v.get("OPENAI_EMBEDDING_MODEL", ""),
        embedding_dim=int(v.get("SS01_EMBEDDING_DIM", "1536")),
        langsmith_api_key=v.get("LANGSMITH_API_KEY", ""),
        langsmith_endpoint=v.get("LANGSMITH_ENDPOINT", ""),
        langsmith_tracing=tracing and bool(v.get("LANGSMITH_API_KEY")),
        langsmith_project=v.get("SS01_LANGSMITH_PROJECT", "ss01-starter-kit"),
        schema=SCHEMA,   # 마이그레이션·체크포인터와 같은 고정 이름(설정으로 바꾸지 않는다)
        corpus_dir=Path(v.get("SS01_CORPUS_DIR") or str(DATA_DIR / "corpus" / "pdf")),
        workspace_root=_kit_path(v.get("SS01_WORKSPACE_ROOT"), out_base / "workspaces"),
        outbox_dir=_kit_path(v.get("SS01_OUTBOX_DIR"), out_base / "outbox"),
        cors_origins=tuple(o.strip() for o in v.get("SS01_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()),
        agent_max_model_calls=int(v.get("SS01_AGENT_MAX_MODEL_CALLS", "40")),
        agent_max_tool_calls=int(v.get("SS01_AGENT_MAX_TOOL_CALLS", "40")),
        agent_max_wall_seconds=float(v.get("SS01_AGENT_MAX_WALL_SECONDS", "420")),
        agent_max_total_tokens=int(v.get("SS01_AGENT_MAX_TOTAL_TOKENS", "400000")),
        agent_mode="fixture" if v.get("SS01_AGENT_MODE", "live").strip().lower() == "fixture" else "live",
        fixture_script=v.get("SS01_FIXTURE_SCRIPT", "demo"),
        fixture_delay=float(v.get("SS01_FIXTURE_DELAY", "0") or 0),
        reasoning_effort=v.get("SS01_REASONING_EFFORT", "low"),
        inbox_watch=v.get("SS01_INBOX_WATCH", "1").strip() == "1",
        max_queued_runs=int(v.get("SS01_MAX_QUEUED_RUNS", "10")),
        sse_max_seconds=float(v.get("SS01_SSE_MAX_SECONDS", "900")),
        approval_ttl_minutes=_ttl_minutes(v.get("SS01_APPROVAL_TTL_MINUTES", "")),
        notify_mode=notify_mode_check(v.get("SS01_NOTIFY_MODE"))[0],
        relay_url=v.get("SS01_RELAY_URL", "").strip(),
        relay_token=v.get("SS01_RELAY_TOKEN", ""),
        app_public_url=(v.get("SS01_APP_PUBLIC_URL") or "http://localhost:5173").rstrip("/"),
        approver_pin=v.get("SS01_APPROVER_PIN", ""),
        notifications_dir=_kit_path(v.get("SS01_NOTIFICATIONS_DIR"), out_base / "notifications"),
        anthropic_api_key=v.get("ANTHROPIC_API_KEY", ""),
        coordinator_model=v.get("SS01_COORDINATOR_MODEL", "").strip(),
        research_model=v.get("SS01_RESEARCH_MODEL", "").strip(),
        safety_model=v.get("SS01_SAFETY_MODEL", "").strip(),
    )


def configure_tracing_env(settings: Settings | None = None) -> None:
    """LangSmith 환경변수를 SS01 전용 project로 고정한다. 키가 없으면 tracing을 끈다."""
    s = settings or get_settings()
    if s.langsmith_tracing:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_API_KEY"] = s.langsmith_api_key
        if s.langsmith_endpoint:
            os.environ["LANGSMITH_ENDPOINT"] = s.langsmith_endpoint
        os.environ["LANGSMITH_PROJECT"] = s.langsmith_project
        # 공용 .env의 agent-address 방식 대상은 SS01에서 쓰지 않는다(project와 동시 지정 방지).
        os.environ.pop("LANGSMITH_AGENT_ID", None)
        os.environ.pop("LANGSMITH_AGENT_ENVIRONMENT", None)
    else:
        os.environ["LANGSMITH_TRACING"] = "false"
    if s.openai_api_key:
        os.environ.setdefault("OPENAI_API_KEY", s.openai_api_key)
