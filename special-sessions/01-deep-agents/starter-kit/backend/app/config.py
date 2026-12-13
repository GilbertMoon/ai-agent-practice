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
)
SCHEMA = "ss01_safetymate"            # migrations/*.sql과 같은 이름(체크포인터는 ss01_checkpoints)
SECRET_KEYS = ("OPENAI_API_KEY", "LANGSMITH_API_KEY", "SS01_DATABASE_URL", "SS01_PG_PASSWORD")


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

    @property
    def live_ready(self) -> bool:
        return bool(self.openai_api_key and self.chat_model and self.embedding_model)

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
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    v = _load_env()
    tracing = (v.get("SS01_LANGSMITH_TRACING") or v.get("LANGSMITH_TRACING") or "false").lower() == "true"
    url = v.get("SS01_DATABASE_URL", "")
    db_name = v.get("SS01_DATABASE_NAME", "")   # 격리 DB로 바꿀 때: 비밀번호를 명령줄에 쓰지 않도록 이름만 바꾼다
    suffix = v.get("SS01_DATABASE_SUFFIX", "")  # _offline(오프라인 데모) | _test(자동 검사): 메인 DB 이름 뒤에 붙인다
    if url and suffix and not db_name:
        if not re.fullmatch(r"_[a-z0-9_]{1,20}", suffix):
            raise ValueError("SS01_DATABASE_SUFFIX는 _offline 같은 소문자 접미사여야 합니다.")
        db_name = url.split("?", 1)[0].rsplit("/", 1)[1] + suffix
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
        workspace_root=Path(v.get("SS01_WORKSPACE_ROOT", str(OUTPUTS_DIR / "workspaces"))),
        outbox_dir=Path(v.get("SS01_OUTBOX_DIR", str(OUTPUTS_DIR / "outbox"))),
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
