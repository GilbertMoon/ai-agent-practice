"""환경 점검: 설정 존재 여부, PostgreSQL/pgvector, (옵션) 실제 LLM·Embedding·LangSmith 연결.

    python -m app.cli.check_env            # 오프라인 점검(DB 포함)
    python -m app.cli.check_env --live     # 실제 API 1회씩 호출(최소 토큰)

비밀 값은 출력하지 않는다. 결과는 JSON으로 출력한다.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import time
from importlib.metadata import PackageNotFoundError, version

from app.config import configure_tracing_env, get_settings

# 오류 메시지에 섞일 수 있는 키·접속 문자열을 가린다(runs.SECRETISH와 같은 규칙, 무거운 import를 피하려고 복제).
SECRETISH = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|lsv2_[A-Za-z0-9_\-]+|Bearer\s+\S+|postgres(?:ql)?://\S+)")
PROJECT_ID = re.compile(r"\b(proj|org)[_-][A-Za-z0-9]+")   # OpenAI 프로젝트(proj_)·조직(org-) ID는 출력하지 않는다


def _detail(exc: BaseException) -> str:
    return PROJECT_ID.sub(r"\1_<redacted>", SECRETISH.sub("[REDACTED]", str(exc)))[:200]


PACKAGES = ("deepagents", "langchain", "langchain-core", "langchain-openai", "langgraph",
            "langgraph-checkpoint-postgres", "langsmith", "openai", "fastapi", "psycopg", "pgvector", "pypdf")


def _versions() -> dict:
    out = {}
    for p in PACKAGES:
        try:
            out[p] = version(p)
        except PackageNotFoundError:
            out[p] = None
    return out


def check_db(s) -> dict:
    import psycopg
    try:
        with psycopg.connect(s.database_url, connect_timeout=5) as c:
            server = c.execute("show server_version").fetchone()[0]
            ext = c.execute("select extversion from pg_extension where extname='vector'").fetchone()
            available = c.execute("select default_version from pg_available_extensions where name='vector'").fetchone()
            return {"status": "PASS", "server_version": server, "vector_installed": ext[0] if ext else None,
                    "vector_available": available[0] if available else None}
    except Exception as exc:  # noqa: BLE001
        return {"status": "FAIL", "error": type(exc).__name__}


def check_llm(s) -> dict:
    from langchain_openai import ChatOpenAI
    t0 = time.perf_counter()
    try:
        llm = ChatOpenAI(model=s.chat_model, api_key=s.openai_api_key, max_retries=1, timeout=60)
        msg = llm.invoke("Reply with the single word OK.")
        return {"status": "PASS", "model": s.chat_model, "reply_chars": len(str(msg.content)),
                "usage": msg.usage_metadata, "response_model": (msg.response_metadata or {}).get("model_name"),
                "ms": round((time.perf_counter() - t0) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"status": "FAIL", "model": s.chat_model, "error": type(exc).__name__, "detail": _detail(exc)}


def check_embedding(s) -> dict:
    from openai import OpenAI
    try:
        r = OpenAI(api_key=s.openai_api_key, max_retries=1, timeout=60).embeddings.create(
            model=s.embedding_model, input=["산업안전 임베딩 점검"])
        dim = len(r.data[0].embedding)
        return {"status": "PASS" if dim == s.embedding_dim else "FAIL", "model": s.embedding_model, "dim": dim,
                "expected_dim": s.embedding_dim, "prompt_tokens": r.usage.prompt_tokens}
    except Exception as exc:  # noqa: BLE001
        return {"status": "FAIL", "model": s.embedding_model, "error": type(exc).__name__, "detail": _detail(exc)}


def check_role_models(s, client=None, llm_status: str = "PASS") -> list[dict]:
    """설정된 역할 모델(SS01_<ROLE>_MODEL)을 토큰 비용 없이 확인한다(OpenAI models.retrieve 1회씩, 같은 모델은 1번만).

    - CHAT_MODEL과 같은 모델은 위 LLM 호출로 이미 확인했으므로 다시 부르지 않는다.
    - claude- 모델은 Anthropic 경로라 여기서 호출하지 않는다(키 설정 여부만 본다).
    - 403(이 프로젝트에 접근 권한 없음)·404(없는 모델)는 FAIL: 그 역할을 쓰는 실행이 FAILED로 끝나기 전에 알린다(#326 K5).
      권한이 제한된 모델은 models.retrieve가 404를 돌려주므로 이때만 최소 채팅 호출로 403/404를 가린다.
    """
    from app.config import ROLES
    out, seen = [], {}
    for role in ROLES:
        name = getattr(s, f"{role}_model", "")
        if not name:
            continue
        row = {"role": role, "model": name}
        if name == s.chat_model:
            row.update(status=llm_status, calls=0, detail="CHAT_MODEL과 같음(위 LLM 호출 결과를 따름)")
        elif name.startswith("claude-"):
            row.update(status="INFO" if s.anthropic_api_key else "FAIL", calls=0,
                       detail="Anthropic 모델: 이 점검은 호출하지 않음(ANTHROPIC_API_KEY "
                              + ("설정됨)" if s.anthropic_api_key else "없음 → 이 역할 실행은 실패합니다)"))
        elif name in seen:
            row.update({k: v for k, v in seen[name].items() if k not in ("role", "calls")}, calls=0)
        else:
            if client is None:
                from openai import OpenAI
                client = OpenAI(api_key=s.openai_api_key, max_retries=1, timeout=30)
            row.update(_probe_model(client, name, role))
            seen[name] = row
        out.append(row)
    return out


def _probe_model(client, name: str, role: str) -> dict:
    """models.retrieve(토큰 없음). 404면 프로젝트 권한 제한일 수 있어(목록·조회에서 숨김) 최소 채팅 호출 1회로 실제 사유
    (403 권한 없음 / 404 없는 모델)를 확인한다. 거부된 호출은 토큰을 쓰지 않는다."""
    fix = f" → .env의 SS01_{role.upper()}_MODEL을 비우거나(CHAT_MODEL 사용) 접근 가능한 모델로 바꾸세요."
    try:
        m = client.models.retrieve(name)
        return {"status": "PASS", "detail": f"접근 가능(models.retrieve: {getattr(m, 'id', name)})", "calls": 1}
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", None) != 404:
            return {"status": "FAIL", "calls": 1, "error": type(exc).__name__,
                    "http_status": getattr(exc, "status_code", None), "detail": f"모델 확인 실패: {_detail(exc)}"}
    try:
        r = client.chat.completions.create(model=name, messages=[{"role": "user", "content": "OK"}],
                                           max_completion_tokens=16)
        u = getattr(r, "usage", None)
        return {"status": "PASS", "calls": 2, "usage_tokens": getattr(u, "total_tokens", None),
                "detail": "모델 조회에는 없지만 호출은 됨(최소 호출 1회로 확인)"}
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "status_code", None)
        why = {403: "403 이 OpenAI 프로젝트에 이 모델 접근 권한이 없음",
               404: "404 없는 모델 이름"}.get(code, type(exc).__name__)
        return {"status": "FAIL", "calls": 2, "error": type(exc).__name__, "http_status": code,
                "detail": f"{why}{fix} 원문: {_detail(exc)}"}


def check_langsmith(s) -> dict:
    if not s.langsmith_api_key:
        return {"status": "BLOCKED", "reason": "LANGSMITH_API_KEY missing"}
    try:
        from langsmith import Client
        client = Client(api_key=s.langsmith_api_key, api_url=s.langsmith_endpoint or None)
        projects = list(client.list_projects(limit=5))
        return {"status": "PASS", "endpoint": s.langsmith_endpoint or "default", "visible_projects": len(projects),
                "target_project": s.langsmith_project}
    except Exception as exc:  # noqa: BLE001
        return {"status": "FAIL", "error": type(exc).__name__, "detail": _detail(exc)}


NODE_MIN = (20, 19)          # vite 8·rolldown·@vitejs/plugin-react: ^20.19.0 || >=22.12.0 (frontend/package-lock.json)
NODE_RECOMMENDED = "22.13 이상(22.x) 또는 24 LTS"   # vitest 5: ^22.12 || ^24, jsdom 29: ^22.13 || >=24


def node_version_row(ver: str) -> tuple[str, str, str]:
    """`node --version` 출력(v22.13.0 등)을 판정한다. 20.19 미만이면 화면(vite)이 돌지 않으므로 FAIL."""
    m = re.match(r"v(\d+)\.(\d+)", ver or "")
    if not m:
        return ("Node.js", "FAIL", ver or "버전 확인 실패")
    major, minor = int(m.group(1)), int(m.group(2))
    vite_ok = (major == 20 and minor >= 19) or (major, minor) >= (22, 12)
    if (major, minor) < NODE_MIN:
        return ("Node.js", "FAIL", f"{ver} → 너무 낮음. 최소 20.19, 권장 {NODE_RECOMMENDED}로 올리세요(vite 8 요구 사항)")
    if not vite_ok:
        return ("Node.js", "FAIL", f"{ver} → vite 8 지원 범위(20.19+ 또는 22.12+) 밖. 권장 {NODE_RECOMMENDED}로 바꾸세요")
    if not ((major == 22 and minor >= 13) or major == 24 or major >= 26):
        return ("Node.js", "PASS", f"{ver} (화면 실행 가능. 권장 {NODE_RECOMMENDED}: 프런트엔드 단위 시험(vitest·jsdom)은 이 버전을 공식 지원하지 않음)")
    return ("Node.js", "PASS", ver)


def frontend_rows(app_root) -> list[tuple[str, str, str]]:
    """4교시 화면 실행에 필요한 Node.js와 프런트엔드 패키지(npm ci 결과)."""
    node = shutil.which("node")
    if node:
        try:
            ver = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception as exc:  # noqa: BLE001
            ver = f"실행 실패 {type(exc).__name__}"
        node_row = node_version_row(ver)
    else:
        node_row = ("Node.js", "FAIL", "없음 → Node.js 22.13 이상(22.x) 또는 24 LTS 설치(최소 20.19, 4교시 화면 실행에 필요)")
    nm = app_root / "frontend" / "node_modules"
    npm_row = ("npm 패키지", "PASS" if nm.is_dir() else "FAIL",
               "frontend\\node_modules" if nm.is_dir() else "없음 → .\\scripts\\setup.ps1")
    return [node_row, npm_row]


def live_usage_line(report: dict) -> str:
    """-Live 점검이 쓴 호출·토큰(비용 확인용). 역할 모델 확인은 models.retrieve(토큰 없음)와, 조회되지 않는 모델에만
    최소 채팅 호출(거부되면 토큰 없음)을 쓴다."""
    u = (report.get("llm") or {}).get("usage") or {}
    llm_calls = 1 if report.get("llm") else 0
    emb = report.get("embedding") or {}
    roles = report.get("role_models") or []
    retrieve = sum(r.get("calls", 0) for r in roles)
    role_tokens = sum(r.get("usage_tokens") or 0 for r in roles)
    out_det = u.get("output_token_details") or {}
    return (f"사용량: LLM 호출 {llm_calls}회(입력 {u.get('input_tokens', '?')}·출력 {u.get('output_tokens', '?')} 토큰"
            f"{', 그중 추론 ' + str(out_det.get('reasoning')) if out_det.get('reasoning') is not None else ''}), "
            f"Embedding 호출 {1 if emb else 0}회({emb.get('prompt_tokens', '?')} 토큰), "
            f"역할 모델 확인 요청 {retrieve}회(토큰 {role_tokens})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    configure_tracing_env(s)
    from app.config import APP_ROOT
    py_ok = platform.python_version().startswith("3.12.")
    pkgs = _versions()
    rows = [*frontend_rows(APP_ROOT),
            ("Python 3.12", "PASS" if py_ok else "FAIL", platform.python_version()),
            ("패키지 설치", "PASS" if all(pkgs.values()) else "FAIL",
             ", ".join(k for k, v in pkgs.items() if not v) or f"deepagents {pkgs.get('deepagents')}"),
            (".env 파일", "PASS" if (APP_ROOT / ".env").exists() else "FAIL", "starter-kit\\.env"),
            ("SS01_DATABASE_URL", "PASS" if s.database_url else "FAIL", "set" if s.database_url else "missing")]
    report = {"python": platform.python_version(), "platform": platform.platform(), "settings": s.describe(),
              "packages": pkgs, "db": check_db(s)}
    d = report["db"]
    rows.append(("DB 연결", d["status"], d.get("server_version") or d.get("error", "")))
    if d["status"] == "PASS":
        from app.cli.prepare_db import pgvector_ok
        vec = d.get("vector_installed") or d.get("vector_available")
        if vec and not pgvector_ok(vec):
            rows.append(("pgvector", "FAIL", f"{vec} → 0.8 이상 필요(hnsw.iterative_scan). pgvector를 올리거나 옵션 B(Docker)"))
        else:
            rows.append(("pgvector", "PASS" if vec else "FAIL",
                         f"설치됨 {d['vector_installed']}" if d.get("vector_installed") else
                         (f"사용 가능 {vec} (init-db.ps1이 설치)" if vec else "pgvector 확장이 없음")))
    keys = "set" if s.openai_api_key else "missing"
    rows.append(("OpenAI 키(Live 실습)", "PASS" if s.live_ready else "INFO",
                 f"key {keys}, chat {s.chat_model or 'missing'}, embedding {s.embedding_model or 'missing'}"
                 + ("" if s.live_ready else " → 키 없이도 -Offline 실습은 가능")))
    from app.config import _load_env, notify_mode_check, ttl_minutes_check
    ttl, ttl_note = ttl_minutes_check(_load_env().get("SS01_APPROVAL_TTL_MINUTES"))
    if ttl_note:
        rows.append(("승인 유효시간", "WARN", f"SS01_APPROVAL_TTL_MINUTES: {ttl_note} → .env에 분 단위 정수를 적으세요"))
    mode_note = notify_mode_check(_load_env().get("SS01_NOTIFY_MODE"))[1]
    if mode_note:
        rows.append(("알림 모드", "WARN", f"SS01_NOTIFY_MODE: {mode_note} → .env에 off, preview, relay 중 하나를 적으세요"))
    if args.live:
        report["llm"] = check_llm(s)
        report["embedding"] = check_embedding(s)
        report["langsmith"] = check_langsmith(s)
        rows.append(("LLM 호출", report["llm"]["status"], report["llm"].get("detail") or s.chat_model))
        rows.append(("Embedding 호출", report["embedding"]["status"],
                     report["embedding"].get("detail") or f"dim {report['embedding'].get('dim')}"))
        report["role_models"] = check_role_models(s, llm_status=report["llm"]["status"]) if s.openai_api_key else []
        for r in report["role_models"]:
            rows.append((f"역할 모델 {r['role']}", r["status"], f"{r['model']}: {r['detail']}"))
        rows.append(("LangSmith(선택)", report["langsmith"]["status"] if report["langsmith"]["status"] != "BLOCKED" else "INFO",
                     report["langsmith"].get("reason") or report["langsmith"].get("detail")
                     or f"project {s.langsmith_project}"))
        if report["langsmith"]["status"] == "PASS" and not s.langsmith_tracing:
            # 키 접속만 PASS이고 추적이 꺼져 있으면 2교시 S2-2에서야 Trace가 없다는 것을 알게 된다
            rows.append(("LangSmith 추적", "INFO", "LANGSMITH_TRACING=false → Trace가 기록되지 않습니다. "
                         "2교시 전에 .env에서 LANGSMITH_TRACING=true로 바꾸세요"))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    for name, st, detail in rows:
        print(f"  {st:<5} {name:<22} {detail}")
    if args.live:
        print("  " + live_usage_line(report))
    # FAIL 줄이 하나라도 있으면 전체 FAIL(선택 항목 LangSmith만 예외).
    required = [r for r in rows if r[1] == "FAIL" and not (r[0] == "LangSmith(선택)")]
    if required:
        print("  실패 항목: " + ", ".join(r[0] for r in required))
    if not args.live and any(r[0] == "DB 연결" and r[1] == "FAIL" for r in rows):
        print("  힌트: DB가 아직 없다면 .\\scripts\\init-db.ps1 을 먼저 실행하세요(옵션 B는 start-db-docker.ps1 먼저).")
    print(f"CHECK-ENV{' (Live)' if args.live else ''}: {'PASS' if not required else 'FAIL'}")
    return 1 if required else 0


if __name__ == "__main__":
    sys.exit(main())
