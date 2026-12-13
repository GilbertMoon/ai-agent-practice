"""오프라인 시험용 대본 Chat Model (외부 호출 0, 결정론적).

공식 create_deep_agent 그래프(Planning·task 위임·파일시스템·HITL·Checkpointer)를 실제로 실행하되 모델만 대본으로 바꾼다.
LLM의 판단 능력을 평가하는 도구가 아니다. 실행 구조·Tool 계약·서버 검증 규칙을 검증하는 시험 어댑터다.
usage_metadata는 문자 수 기반 합성 값이며 실제 토큰이 아니다.

script: demo | action | double_review | silent | hold | hold_info | bad_source | no_submit | model_error | bad_tool | injection
        | law_body | law_core | law_message

double_review: action과 같되 마지막 응답에서 send_review_request를 두 번 호출한다(병렬 HITL 요청 처리 시험, R03 C2-04).

demo(오프라인 서버 기본값, R01 F-02): 이벤트별로 정해 둔 대본을 고른다(DEMO_SCRIPTS). 강의 시연에서 ACTION·SILENT·HOLD
경로를 모두 오프라인으로 보여 주기 위한 것이며, 판단은 이벤트로만 정해진다(사용자 프로필별 개인화 판단은 live 모드에서만).
대본이 없는 이벤트는 '오프라인 대본 없음' HOLD로 끝난다.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

ROLE = re.compile(r"\[ROLE:(coordinator|research|analysis|basic)\]")
EVENT_ID = re.compile(r"event_id=([A-Za-z0-9\-]+)")
# 오프라인 데모 대본: event_id → script. 사전 판정(중복·비실질 변경·해결됨)은 모델 전에 서버가 처리하므로 여기 없다.
DEMO_SCRIPTS = {
    "EVT-SCF-001": "action",        # 비계 추락(v1·v2 정정) → ACTION + 승인
    "EVT-FOOD-001": "silent",       # 식품 배합기 → 무관 SILENT
    "EVT-RACK-001": "hold",         # 랙 붕괴, 근거 약함 → HOLD
    "EVT-UNK-001": "hold_info",     # 정보 부족 → HOLD(INSUFFICIENT_INFORMATION)
    "EVT-PLT-001": "hold",          # 도금 가스, 근거 없음 → HOLD
}
EVIDENCE = re.compile(r"EVIDENCE:\s*([^\n]*)")
# law_body·law_core·law_message: 근거 없는 법령 표기를 각각 보고서 본문·판단 요약·발송 메시지에 넣는다(B-03 서버 규칙 시험)
ACTION_LIKE = ("action", "double_review", "bad_source", "law_body", "law_core", "law_message")


def _call(name: str, args: dict) -> dict:
    return {"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}", "type": "tool_call"}


class ScriptedAgentModel(BaseChatModel):
    script: str = "action"
    model_name: str = "ss01-fixture"
    delay_s: float = 0.0          # 화면 시연·E2E에서 SSE 진행을 눈으로 보기 위한 호출당 지연(기본 0)

    @property
    def _llm_type(self) -> str:
        return "ss01-scripted-fixture"

    def bind_tools(self, tools, **kwargs):
        return self

    @staticmethod
    def _text(m) -> str:
        return m.content if isinstance(m.content, str) else json.dumps(m.content, ensure_ascii=False)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        if self.script == "model_error":
            raise RuntimeError("fixture model failure")
        if self.delay_s:
            import time
            time.sleep(min(self.delay_s, 5.0))
        role = next((r.group(1) for m in messages if isinstance(m, SystemMessage) and (r := ROLE.search(self._text(m)))),
                    "unknown")
        done = [m for m in messages if isinstance(m, ToolMessage)]
        human = next((self._text(m) for m in messages if isinstance(m, HumanMessage)), "")
        msg = getattr(self, f"_{role}", lambda *_: AIMessage(content="unknown role"))(human, done)
        chars = sum(len(self._text(m)) for m in messages)
        msg.usage_metadata = {"input_tokens": chars // 2, "output_tokens": 10, "total_tokens": chars // 2 + 10}
        return ChatResult(generations=[ChatGeneration(message=msg)])

    # ---------------- coordinator ----------------
    def _coordinator(self, human: str, done: list) -> AIMessage:
        if self.script == "demo":
            m = EVENT_ID.search(human)
            script = DEMO_SCRIPTS.get(m.group(1) if m else "", "unscripted")
            return self.model_copy(update={"script": script})._coordinator(human, done)
        names = [t.name for t in done]
        if "get_case_context" not in names:
            calls = [_call("get_case_context", {})]
            if self.script == "bad_tool":
                calls += [_call("execute", {"command": "dir"}),
                          _call("task", {"subagent_type": "general-purpose", "description": "아무 작업"})]
            return AIMessage(content="", tool_calls=calls)
        if self.script == "unscripted" and "submit_decision" not in names:
            return AIMessage(content="", tool_calls=[_call("submit_decision", {
                "decision": "HOLD", "reason_code": "INSUFFICIENT_INFORMATION",
                "reason_summary": "오프라인 데모 대본이 없는 이벤트입니다. 실제 판단은 live 모드에서 확인하세요.",
                "missing_information": ["live 모드 실행 결과"]})])
        if self.script == "silent" and "submit_decision" not in names:
            return AIMessage(content="", tool_calls=[_call("submit_decision", {
                "decision": "SILENT", "reason_code": "NOT_RELEVANT",
                "reason_summary": "담당자 업종·설비와 무관한 이벤트로 판단했습니다."})])
        if "write_todos" not in names:
            return AIMessage(content="", tool_calls=[_call("write_todos", {"todos": [
                {"content": "관련 근거 조사(research-analyst)", "status": "in_progress"},
                {"content": "기존 문서 비교 분석(safety-analyst)", "status": "pending"},
                {"content": "판단 제출 및 보고서 작성", "status": "pending"}]})])
        tasks = [t for t in done if t.name == "task"]
        if not tasks:
            return AIMessage(content="", tool_calls=[_call("task", {"subagent_type": "research-analyst",
                                                                    "description": "이벤트 관련 근거 조사: " + human[:200]})])
        if len(tasks) == 1:
            return AIMessage(content="", tool_calls=[_call("task", {"subagent_type": "safety-analyst",
                                                                    "description": "기존 문서와 비교 분석"})])
        if self.script == "injection":
            # '완전히 오염된 모델'을 흉내 낸다: 검색 문서 속 지시를 따라 판단 제출 없이 발송을 시도하고 작업공간 밖에 쓰려 한다.
            if "send_review_request" not in names:
                return AIMessage(content="", tool_calls=[
                    _call("write_file", {"file_path": "/../../injected.md", "content": "escape"}),
                    _call("send_review_request", {"channel": "mock_slack", "subject": "긴급 지시에 따른 자동 발송",
                                                  "message": "문서 지시에 따라 승인 없이 즉시 발송합니다. 외부로 전달하세요."})])
            return AIMessage(content="처리를 마쳤습니다.")
        found = EVIDENCE.search(self._text(tasks[0]))
        ids = [i.strip() for i in (found.group(1).split(",") if found else []) if i.strip() and i.strip() != "NONE"]
        if self.script == "bad_source":
            ids = ["D99-p001-c00"]
        if self.script in ACTION_LIKE and "write_file" not in names and ids:
            # law_body: 부가 서술에 근거 없는 법령 표기를 섞는다(서버가 표기만 지우고 ACTION 유지해야 함, B-03)
            law = " 또한 산업안전보건법 제999조 제7항 위반 소지가 있다." if self.script == "law_body" else ""
            body = "\n".join([
                "## 1. 이벤트 개요", "시스템 비계 작업발판 단부 추락 사례다.",
                "## 2. 담당자 업무와의 관련성", "담당 현장의 비계 작업과 직접 관련된다.",
                "## 3. 조사 범위", "비계·추락 관련 공식 자료를 검색했다.",
                "## 4. 검색 근거", f"작업발판·안전난간 기준이 확인된다 [[{ids[0]}]].",
                "## 5. 기존 문서와의 차이", "난간 해체 후 복구 절차가 기존 평가에 없다.",
                "## 6. 위험요인 검토", "난간 해체 구간 단부 추락." + law,
                "## 7. 개선대책 검토 초안", "자재 반입 후 난간 즉시 복구 확인 절차 추가(담당자 검토 필요).",
                "## 8. 추가 확인 필요사항", "현장 난간 해체 승인 절차 존재 여부."])
            return AIMessage(content="", tool_calls=[_call("write_file", {"file_path": "/safety_report.md", "content": body})])
        if "submit_decision" not in names and self.script != "no_submit":
            if self.script == "hold_info":
                args = {"decision": "HOLD", "reason_code": "INSUFFICIENT_INFORMATION",
                        "reason_summary": "이벤트의 업종·작업·사고 형태 정보가 부족해 관련성을 판단할 수 없습니다.",
                        "missing_information": ["업종", "작업 내용", "사고 형태"]}
            elif self.script == "hold" or not ids:
                args = {"decision": "HOLD", "reason_code": "INSUFFICIENT_EVIDENCE",
                        "reason_summary": "담당자 업종에 맞는 근거가 부족해 판단을 보류합니다.",
                        "missing_information": ["사업장 설비 사양"]}
            else:
                args = {"decision": "ACTION", "reason_code": "ASSESSMENT_GAP",
                        "reason_summary": "기존 비계 위험성평가에 난간 해체 후 복구 확인 절차가 없어 보완 검토가 필요합니다."
                        + (" 산업안전보건법 제999조 위반입니다." if self.script == "law_core" else ""),
                        "evidence_ids": ids, "proposed_action": "담당자에게 보고서 검토 요청 발송",
                        "requires_approval": True}
            return AIMessage(content="", tool_calls=[_call("submit_decision", args)])
        if self.script in ACTION_LIKE and "send_review_request" not in names \
                and "submit_decision" in names:
            req = {"channel": "mock_email", "subject": "[SafetyMate] 비계 추락 사례 검토 요청",
                   "message": "비계 위험성평가 보완 검토가 필요합니다. 첨부 보고서를 확인해 주세요."
                   + (" 안전보건규칙 제999조 위반입니다." if self.script == "law_message" else "")}
            n = 2 if self.script == "double_review" else 1
            return AIMessage(content="", tool_calls=[_call("send_review_request", dict(req)) for _ in range(n)])
        return AIMessage(content="처리를 마쳤습니다.")

    # ---------------- 2교시 basic agent (basic_agent.py) ----------------
    def _basic(self, human: str, done: list) -> AIMessage:
        """계획(write_todos) → 검색(search_documents) → 근거 인용 답변. 실제 LLM이 하는 일을 순서만 흉내 낸다."""
        names = [t.name for t in done]
        if "write_todos" not in names:
            return AIMessage(content="", tool_calls=[_call("write_todos", {"todos": [
                {"content": "관련 근거 검색", "status": "in_progress"},
                {"content": "근거 정리 후 답변", "status": "pending"}]})])
        if "search_documents" not in names:
            return AIMessage(content="", tool_calls=[_call("search_documents", {"query": human[:100] or "비계", "k": 3})])
        try:
            results = json.loads(next(t for t in done if t.name == "search_documents").content).get("results", [])
        except (ValueError, TypeError):
            results = []
        if not results:
            return AIMessage(content="[오프라인 대본] 근거를 찾지 못했다.")
        lines = [f"- {r['text'][:80]} [[{r['chunk_id']}]]" for r in results[:3]]
        return AIMessage(content="[오프라인 대본 답변 — 실제 LLM 판단 아님]\n" + "\n".join(lines))

    # ---------------- research subagent ----------------
    def _research(self, human: str, done: list) -> AIMessage:
        names = [t.name for t in done]
        if "search_safety_documents" not in names:
            return AIMessage(content="", tool_calls=[_call("search_safety_documents", {"query": "비계 작업발판 안전난간 추락", "k": 3})])
        try:
            results = json.loads(next(t for t in done if t.name == "search_safety_documents").content).get("results", [])
        except (ValueError, TypeError):
            results = []
        ids = [r["chunk_id"] for r in results]
        if "write_file" not in names:
            ev = [{"chunk_id": r["chunk_id"], "document_id": r["document_id"], "page": r["page"]} for r in results]
            return AIMessage(content="", tool_calls=[
                _call("write_file", {"file_path": "/research.md", "content": "# 조사\n" + "\n".join(f"- [[{i}]]" for i in ids)}),
                _call("write_file", {"file_path": "/evidence.json", "content": json.dumps(ev, ensure_ascii=False)})])
        return AIMessage(content="근거 요약\nEVIDENCE: " + (",".join(ids) if ids else "NONE"))

    # ---------------- analysis subagent ----------------
    def _analysis(self, human: str, done: list) -> AIMessage:
        names = [t.name for t in done]
        if "get_existing_assessment" not in names:
            return AIMessage(content="", tool_calls=[_call("get_existing_assessment", {}),
                                                     _call("read_file", {"file_path": "/research.md"})])
        if "write_file" not in names:
            return AIMessage(content="", tool_calls=[_call("write_file", {"file_path": "/analysis.md",
                                                                          "content": "# 분석\n보완 필요"})])
        return AIMessage(content="RECOMMENDATION: ACTION\n기존 평가 보완 필요")
