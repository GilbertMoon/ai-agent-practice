"""create_deep_agent 구성.

- 메인(coordinator): 도메인 Tool + write_todos(TodoListMiddleware) + task(서브에이전트 위임) + 파일시스템.
- research-analyst: search_safety_documents + 파일 쓰기(/research.md, /evidence.json).
- safety-analyst: get_existing_assessment + 파일 읽기/쓰기(/analysis.md).
- Backend: FilesystemBackend(root_dir=<workspace>/<user_id>/<run_id>, virtual_mode=True) — 실행·사용자별 격리, '..'·절대경로 차단.
- HITL: interrupt_on={'send_review_request': approve|reject}. Checkpointer(PostgresSaver)로 재시작 후 재개.
- 기본 general-purpose 서브에이전트와 execute/glob/grep/delete는 HarnessProfile로 끄고, GuardMiddleware로 한 번 더 차단.
"""
from __future__ import annotations

from pathlib import Path

from deepagents import (FilesystemPermission, GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent,
                        register_harness_profile)
from deepagents.backends import FilesystemBackend
from langchain.agents.middleware import TodoListMiddleware

from app.agents.limits import Budget, GuardMiddleware
from app.agents.prompts import ANALYSIS_PROMPT, MAIN_PROMPT, RESEARCH_PROMPT
from app.agents.tools import RunContext

FS_READ = {"ls", "read_file"}
FS_WRITE = {"write_file", "edit_file"}
MAIN_TOOLS = {"write_todos", "task", "get_case_context",
              "submit_decision", "send_review_request"} | FS_READ | FS_WRITE
RESEARCH_TOOLS = {"search_safety_documents"} | FS_READ | FS_WRITE
ANALYSIS_TOOLS = {"get_existing_assessment"} | FS_READ | FS_WRITE
SUBAGENTS = frozenset({"research-analyst", "safety-analyst"})
HITL_TOOL = "send_review_request"
EXCLUDED_BUILTINS = frozenset({"execute", "glob", "grep", "delete"})

# 작업공간 루트 밖·숨김 경로 쓰기 금지(virtual_mode가 '..'·절대경로를 막고, 여기서 한 번 더 규정)
PERMISSIONS = [
    FilesystemPermission(operations=["write"], paths=["/**/.*", "/.*"], mode="deny"),
]

_registered: set[str] = set()


def register_profile(model) -> None:
    """모델별 HarnessProfile: general-purpose 서브에이전트 비활성화, 위험 built-in 제외(beta API)."""
    # 비공개 모듈 의존: HarnessProfile 키를 deepagents와 같은 규칙으로 만들기 위해 쓴다. requirements.txt에서
    # deepagents 버전을 고정했고, 버전이 바뀌어 사라지면 안전 설정(general-purpose 비활성화)을 조용히 건너뛰지 않고 멈춘다.
    try:
        from deepagents._models import get_model_identifier, get_model_provider
    except ImportError as exc:  # pragma: no cover - 버전 변경 시에만
        raise RuntimeError("deepagents 내부 API(_models)가 바뀌었습니다. requirements.txt의 고정 버전을 확인하세요.") from exc
    provider, ident = get_model_provider(model), get_model_identifier(model)
    key = f"{provider}:{ident}" if provider and ident else (provider or ident)
    if not key or key in _registered:
        return
    register_harness_profile(key, HarnessProfile(
        excluded_tools=EXCLUDED_BUILTINS,
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))
    _registered.add(key)


def workspace_dir(root: Path, user_id: str, run_id: str) -> Path:
    p = (root / user_id / run_id).resolve()
    if not p.is_relative_to(root.resolve()):
        raise ValueError("workspace escapes root")
    p.mkdir(parents=True, exist_ok=True)
    return p


ROLE_OF_SUBAGENT = {"research-analyst": "research", "safety-analyst": "safety"}


def apply_role_models(subagents: list[dict], role_models: dict | None) -> list[dict]:
    """(선택 확장) 역할별 모델: 하위 에이전트 정의의 model만 바꾼다. 도구·프롬프트·가드는 그대로 둔다.
    role_models가 없으면 그대로 반환 → 기본 실습(모든 역할이 같은 모델)과 동일하다."""
    if not role_models:
        return subagents
    out = []
    for sa in subagents:
        role = ROLE_OF_SUBAGENT.get(sa.get("name"))
        if role and role_models.get(role) is not None:
            register_profile(role_models[role])           # 모델별 HarnessProfile(general-purpose 비활성화)
            sa = {**sa, "model": role_models[role]}
        out.append(sa)
    return out


def build_agent(model, ctx: RunContext, tools: dict, budget: Budget, workspace: Path, checkpointer,
                coordinator_tools: set[str] | None = None, role_models: dict | None = None):
    """coordinator_tools: 후속 단계(재지시·승인 후 재개·정책 거절)에서 Coordinator가 쓸 수 있는 Tool을 좁힌다.
    판단·보고서는 첫 단계에서 확정되므로 이후 단계는 send_review_request만 허용한다(판단·파일 재작성 방지).
    role_models: (선택) {"coordinator": m, "research": m, "safety": m}. 없으면 model 하나로 모든 역할을 처리한다."""
    register_profile(model)
    # 실행·사용자별 작업공간 폴더. virtual_mode=True면 '/research.md' 같은 가상 경로가 이 폴더 안으로만 매핑된다.
    backend = FilesystemBackend(root_dir=str(workspace), virtual_mode=True)
    subagents = apply_role_models(make_subagents(model, tools, budget, ctx), role_models)   # TODO 3-3
    # 조회 도구 3개(이벤트·프로필·이전 상태)는 get_case_context 하나로 묶어 준다(모델 호출 2회 절감)
    main_tools = [tools[n] for n in ("get_case_context", "submit_decision", HITL_TOOL)]
    allowed = MAIN_TOOLS if coordinator_tools is None else (MAIN_TOOLS & set(coordinator_tools))
    guard = GuardMiddleware(budget, "coordinator", allowed, ctx.emit, SUBAGENTS,
                            requires={"safety-analyst": "research-analyst"})
#@@TODO 2-4
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 2-4] SafetyMate Deep Agent 조립: 위에서 준비한 재료로 create_deep_agent를 호출해 반환한다.
    #
    # 재료
    # - main_tools: 조정자(coordinator)가 직접 쓰는 도메인 Tool 3개
    # - MAIN_PROMPT: 작업 순서·판단 기준·보고서 형식(prompts.py)
    # - TodoListMiddleware(): write_todos 계획 / guard: 허용 Tool·순서·예산 검사 + 진행 이벤트 기록
    # - subagents: research-analyst, safety-analyst (TODO 3-3에서 만든다)
    # - backend + PERMISSIONS: 작업공간 파일시스템과 숨김 파일 쓰기 금지 규칙
    # - interrupt_on: send_review_request(외부 발송)는 사람이 approve/reject 하기 전까지 멈춘다(Human-in-the-Loop)
    # - checkpointer: 멈춘 상태를 PostgreSQL에 저장 → 승인 후(다른 프로세스에서도) 이어서 실행
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     return create_deep_agent(
    #         model=model, tools=main_tools, system_prompt=MAIN_PROMPT,
    #         middleware=[TodoListMiddleware(), guard], subagents=subagents, backend=backend,
    #         permissions=PERMISSIONS,
    #         interrupt_on={HITL_TOOL: {"allowed_decisions": ["approve", "reject"]}},
    #         checkpointer=checkpointer, name="safetymate")
    #
    # 확인: .\scripts\check-step.ps1 -Step 2 -Todo 2-4
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 2-4] builder.py의 build_agent에서 create_deep_agent를 호출하세요.")
#@@SOLUTION
    # [TODO 2-4] 완료: 도구·프롬프트·계획·가드·Subagent·파일시스템·HITL·체크포인터를 한 그래프로
    return create_deep_agent(
        model=model, tools=main_tools, system_prompt=MAIN_PROMPT,
        middleware=[TodoListMiddleware(), guard], subagents=subagents, backend=backend,
        permissions=PERMISSIONS,
        interrupt_on={HITL_TOOL: {"allowed_decisions": ["approve", "reject"]}},
        checkpointer=checkpointer, name="safetymate")
#@@END


def make_subagents(model, tools: dict, budget: Budget, ctx: RunContext) -> list[dict]:
    """조정자가 task Tool로 일을 맡길 Subagent 2개의 정의(dict) 목록."""
#@@TODO 3-3
    # ─────────────────────────────────────────────────────────────────────────────
    # [TODO 3-3] Subagent 정의: 조정자는 task(subagent_type=이름, description=맡길 일)로 위임한다.
    #
    # 각 dict의 키
    # - name: task에서 부를 이름 / description: 조정자가 언제 맡길지 고르는 설명
    # - system_prompt: Subagent 전용 지시문(prompts.py) / tools: 그 Subagent만 쓰는 도메인 Tool
    # - model: 같은 모델 / middleware: 그 Subagent의 허용 Tool을 검사하는 GuardMiddleware
    # 파일 Tool(ls·read_file·write_file·edit_file)은 Deep Agents가 자동으로 붙인다. 두 Subagent는 같은 작업공간을
    # 쓰므로 research-analyst가 쓴 /research.md를 safety-analyst가 읽을 수 있다.
    #
    # 아래 raise 줄을 지우고 다음 코드를 쓴다(들여쓰기 4칸).
    #
    #     return [
    #         {"name": "research-analyst",
    #          "description": "산업안전 공식 자료 코퍼스에서 이벤트 관련 근거와 유사 사고사례를 검색하고 출처를 정리해 "
    #                         "/research.md, /evidence.json에 저장한다.",
    #          "system_prompt": RESEARCH_PROMPT, "tools": [tools["search_safety_documents"]], "model": model,
    #          "middleware": [GuardMiddleware(budget, "research-analyst", RESEARCH_TOOLS, ctx.emit)]},
    #         {"name": "safety-analyst",
    #          "description": "담당자의 기존 안전관리 문서와 신규 이벤트·근거를 비교해 관련성·보완 필요성·개선안 초안을 "
    #                         "/analysis.md에 작성한다.",
    #          "system_prompt": ANALYSIS_PROMPT, "tools": [tools["get_existing_assessment"]], "model": model,
    #          "middleware": [GuardMiddleware(budget, "safety-analyst", ANALYSIS_TOOLS, ctx.emit)]},
    #     ]
    #
    # 확인: .\scripts\check-step.ps1 -Step 3 -Todo 3-3
    # ─────────────────────────────────────────────────────────────────────────────
    raise NotImplementedError("[TODO 3-3] builder.py의 make_subagents에서 Subagent 2개를 정의하세요.")
#@@SOLUTION
    # [TODO 3-3] 완료: 근거 조사(research-analyst)와 기존 문서 비교(safety-analyst)를 나눠 맡긴다
    return [
        {"name": "research-analyst",
         "description": "산업안전 공식 자료 코퍼스에서 이벤트 관련 근거와 유사 사고사례를 검색하고 출처를 정리해 "
                        "/research.md, /evidence.json에 저장한다.",
         "system_prompt": RESEARCH_PROMPT, "tools": [tools["search_safety_documents"]], "model": model,
         "middleware": [GuardMiddleware(budget, "research-analyst", RESEARCH_TOOLS, ctx.emit)]},
        {"name": "safety-analyst",
         "description": "담당자의 기존 안전관리 문서와 신규 이벤트·근거를 비교해 관련성·보완 필요성·개선안 초안을 "
                        "/analysis.md에 작성한다.",
         "system_prompt": ANALYSIS_PROMPT, "tools": [tools["get_existing_assessment"]], "model": model,
         "middleware": [GuardMiddleware(budget, "safety-analyst", ANALYSIS_TOOLS, ctx.emit)]},
    ]
#@@END
