"""Lesson 17.1~17.4 교육용 실행 (FIXTURE 전용, 외부 호출 0).

서비스와 같은 RAG 체인(build_rag_chain)과 합성 근거를 사용하므로, 학생은 실제 서비스 체인의
단계별 자료형, 직접 Python과의 비교, invoke/batch/ainvoke/stream 차이를 같은 코드로 확인한다.
"""
import asyncio
import json
from time import perf_counter

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableGenerator, RunnableLambda

from chains.models import FIXTURE_MODEL, fixture_rule
from chains.output_parser import ANSWER_PARSER, RagAnswer
from chains.prompts import RAG_PROMPT, SYSTEM_PROMPT, build_prompt_input
from chains.rag_chain import build_rag_chain
from retrieval.retriever import retrieve_fixture

LAB_QUESTIONS = ["안전대 고정장치는 D링보다 어디에 설치하나요?", "죔줄 길이는 얼마 이내로 사용하나요?", "오늘 날씨는 어떤가요?"]


def chain_input(question: str, route: str = "prevention") -> dict:
    return {"question": question, "route": route, "evidence": retrieve_fixture(question)}


def demo_messages(question: str = LAB_QUESTIONS[0]) -> list[dict]:
    """17.1: System / Human / AI 메시지 객체를 직접 만든다."""
    messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=question),
                AIMessage(content="(모델 응답 자리)")]
    return [{"class": type(m).__name__, "type": m.type, "content": m.content[:60]} for m in messages]


def demo_prompt(question: str = LAB_QUESTIONS[0]) -> list[dict]:
    """17.1: Prompt Template 변수 치환 결과 (ChatPromptValue → 메시지 목록)."""
    value = RAG_PROMPT.invoke(build_prompt_input(chain_input(question)))
    return [{"type": m.type, "content": m.content} for m in value.to_messages()]


def demo_stages(question: str = LAB_QUESTIONS[0]) -> list[dict]:
    """17.2: 체인 각 단계의 입력/출력 자료형을 한 단계씩 실행해 기록한다."""
    stage0 = chain_input(question)
    stage1 = build_prompt_input(stage0)
    stage2 = RAG_PROMPT.invoke(stage1)
    stage3 = FIXTURE_MODEL.invoke(stage2)
    stage4 = ANSWER_PARSER.invoke(stage3)
    text_out = StrOutputParser().invoke(stage3)
    return [{"stage": name, "type": type(value).__name__} for name, value in (
        ("chain input", stage0), ("build_prompt_input", stage1), ("RAG_PROMPT", stage2),
        ("FixtureChatModel", stage3), ("PydanticOutputParser", stage4), ("StrOutputParser (text mode)", text_out))]


def direct_python_answer(question: str) -> RagAnswer:
    """17.2 비교용: LangChain 없이 같은 일을 하는 직접 Python 구현."""
    data = chain_input(question)
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps({"role": data["route"], "question": question,
                                                        "evidence": data["evidence"]}, ensure_ascii=False)}]
    payload = json.loads(messages[-1]["content"])
    raw_text = json.dumps(fixture_rule(payload["question"], payload["evidence"]), ensure_ascii=False)
    return RagAnswer.model_validate_json(raw_text)


def compare_direct_and_lcel() -> list[dict]:
    chain = build_rag_chain(FIXTURE_MODEL)
    rows = []
    for q in LAB_QUESTIONS:
        lcel = chain.invoke(chain_input(q))
        direct = direct_python_answer(q)
        rows.append({"question": q, "same": lcel == direct, "abstained": lcel.abstained})
    return rows


def split_pieces(answers):
    """17.4: RunnableGenerator — 완성된 답변 문자열을 단어 조각으로 나눠 흘려보낸다(실제 토큰 아님)."""
    for answer in answers:
        for i, word in enumerate(answer.split(" ")):
            yield word if i == 0 else " " + word


def fail_on_abstained(answer: RagAnswer) -> RagAnswer:
    """실패 처리 실습용 단계: 보류된 답변이면 일부러 예외를 낸다."""
    if answer.abstained:
        raise RuntimeError("synthetic failure for abstained answer")
    return answer


async def _ainvoke_all(chain, inputs):
    return await asyncio.gather(*(chain.ainvoke(x) for x in inputs))


async def run_modes_async(questions: list[str] | None = None) -> dict:
    """17.4: 같은 합성 입력으로 invoke / batch / ainvoke / stream 결과·순서·시간을 비교한다."""
    questions = questions or LAB_QUESTIONS
    chain = build_rag_chain(FIXTURE_MODEL)
    inputs = [chain_input(q) for q in questions]
    out = {"inputs": len(inputs), "mode": "FIXTURE", "external_calls": 0, "runs": {}}

    start = perf_counter()
    invoked = [chain.invoke(x) for x in inputs]
    out["runs"]["invoke"] = {"ms": round((perf_counter() - start) * 1000, 3), "outputs": len(invoked)}

    start = perf_counter()
    batched = chain.batch(inputs, config={"max_concurrency": 2})
    out["runs"]["batch"] = {"ms": round((perf_counter() - start) * 1000, 3), "outputs": len(batched),
                            "same_as_invoke": batched == invoked}

    start = perf_counter()
    awaited = await _ainvoke_all(chain, inputs)
    out["runs"]["ainvoke"] = {"ms": round((perf_counter() - start) * 1000, 3), "outputs": len(awaited),
                              "same_as_invoke": list(awaited) == invoked}

    stream_chain = chain | RunnableLambda(lambda a: a.answer, name="answer_text") | RunnableGenerator(split_pieces)
    start, first_ms, pieces = perf_counter(), None, []
    for piece in stream_chain.stream(inputs[0]):
        if first_ms is None:
            first_ms = round((perf_counter() - start) * 1000, 3)
        pieces.append(piece)
    out["runs"]["stream"] = {"first_piece_ms": first_ms, "total_ms": round((perf_counter() - start) * 1000, 3),
                             "pieces": len(pieces), "joined_equals_invoke": "".join(pieces) == invoked[0].answer,
                             "note": "합성 문자열 조각이며 실제 모델 토큰 스트리밍이 아님"}

    # 실패 처리: 보류된 답변에서만 예외를 내는 단계를 붙여 batch(return_exceptions=True)로 실행
    guarded = chain | RunnableLambda(fail_on_abstained, name="fail_on_abstained")
    batch_with_error = guarded.batch(inputs, config={"max_concurrency": 2}, return_exceptions=True)
    out["failure_handling"] = [type(r).__name__ for r in batch_with_error]
    out["order_preserved"] = [a.answer for a in batched] == [a.answer for a in invoked]
    out["results"] = [{"question": q, "answer": a.answer, "sources": a.sources, "abstained": a.abstained}
                      for q, a in zip(questions, invoked)]
    return out


def run_modes(questions: list[str] | None = None) -> dict:
    return asyncio.run(run_modes_async(questions))
