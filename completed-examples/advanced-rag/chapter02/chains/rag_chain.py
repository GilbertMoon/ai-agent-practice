"""Lesson 17.2 — 핵심 질의응답 LCEL 체인.

    RunnableLambda(build_prompt_input) | RAG_PROMPT | chat model | ANSWER_PARSER
         dict → dict{payload}       → ChatPromptValue → AIMessage → RagAnswer

generate_answer()는 체인을 invoke() 한 번으로 실행하고, 결과의 출처 ID를 검증한다.
근거가 없으면 모델을 호출하지 않고 바로 보류한다(불필요한 LLM 호출 차단).
"""
from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import Runnable, RunnableLambda

from chains.output_parser import ANSWER_PARSER, SourceValidationError, parse_error_summary, validate_sources
from chains.prompts import RAG_PROMPT, build_prompt_input

NO_EVIDENCE_ANSWER = "검증된 근거가 없어 답변을 보류합니다. 교육용 파일럿입니다."  # Starter Kit MOCK 응답과 동일
INVALID_OUTPUT_ANSWER = "모델 응답이 형식 검증을 통과하지 못해 답변을 보류합니다."
UNKNOWN_SOURCE_ANSWER = "모델이 검색되지 않은 출처를 인용해 답변을 보류합니다."
CITATION_CONTRACT_ANSWER = "모델 답변의 인용 표기가 출처 목록과 일치하지 않아 답변을 보류합니다."
# 모델이 스스로 보류한 경우에도 모델이 쓴 보류 문장은 화면에 내보내지 않는다.
# (보류 문장 안에 근거 없는 구체적 사실이 섞일 수 있고, 이를 자동으로 가려낼 방법이 없기 때문)
MODEL_ABSTAINED_ANSWER = "제공된 근거에서 질문에 대한 답을 확인하지 못해 답변을 보류합니다."


def build_rag_chain(model: Runnable) -> Runnable:
    """Prompt → Model → Output Parser를 | 연산자로 연결한 RunnableSequence를 만든다."""
    return RunnableLambda(build_prompt_input, name="build_prompt_input") | RAG_PROMPT | model | ANSWER_PARSER


def generate_answer(question: str, route: str, evidence: list[dict], model: Runnable, callbacks=None) -> dict:
    """체인 실행 + 출처 검증. 반환값: answer, abstained, cited_ids, validation, chain_invoked."""
    if not evidence:
        return {"answer": NO_EVIDENCE_ANSWER, "abstained": True, "cited_ids": [], "chain_invoked": False,
                "validation": {"schema": "SKIPPED", "source_ids": "SKIPPED", "semantic_grounding": "NOT_VERIFIED",
                               "reason": "NO_EVIDENCE"}}
    chain = build_rag_chain(model)
    try:
        result = chain.invoke({"question": question, "route": route, "evidence": evidence},
                              config={"callbacks": callbacks or [], "run_name": "ch02_rag_chain"})
    except OutputParserException as exc:
        return {"answer": INVALID_OUTPUT_ANSWER, "abstained": True, "cited_ids": [], "chain_invoked": True,
                "validation": {"schema": "FAIL", "source_ids": "SKIPPED", "semantic_grounding": "NOT_VERIFIED",
                               "reason": "OUTPUT_INVALID", "errors": parse_error_summary(exc)}}
    try:
        validation = validate_sources(result, evidence)
    except SourceValidationError as exc:
        answer = UNKNOWN_SOURCE_ANSWER if exc.reason == "UNKNOWN_SOURCE" else CITATION_CONTRACT_ANSWER
        return {"answer": answer, "abstained": True, "cited_ids": [], "chain_invoked": True,
                "validation": {"schema": "PASS", "source_ids": "FAIL", "semantic_grounding": "NOT_VERIFIED",
                               "reason": exc.reason, "violations": exc.violations}}
    if result.abstained:
        return {"answer": MODEL_ABSTAINED_ANSWER, "abstained": True, "cited_ids": [], "chain_invoked": True,
                "validation": validation}
    return {"answer": result.answer, "abstained": False, "cited_ids": result.sources,
            "chain_invoked": True, "validation": validation}
