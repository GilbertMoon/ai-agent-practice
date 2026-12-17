"""Generate the Explorer's interactive Building Block SVG from the lecture SVG (plan §6.3 option B).

The original lecture SVG is never modified. Each block (rect + title + subtitle) is wrapped in
<g class="ax-block" data-block-id="..."> without changing any original element, so the drawing is
pixel-identical while overlays are hidden. The source SHA-256 is recorded so a changed original
fails validation until this script is re-run.

Chapter 02 wraps the 16 progress-map blocks; Chapter 03 wraps the 18 blocks of the Indexing/Query
architecture figure (block rect + its texts + its "Ch02 유지"/"Ch03 신규" badge, if any).

Chapter 04, 05 and 06 wrap the 16 blocks of their progress map and append an Explorer supplement band
(drawn from the lecture's PART 00 building-block table) below the unchanged original drawing.

usage: python architecture/scripts/build_block_svg.py [--check] [--chapter chapter02|chapter03|chapter04|chapter05|chapter06]
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CH = ROOT / "architecture" / "chapter02"
# Frozen byte-identical copy of the original Chapter 02 lecture map (commit 24c3784). The lecture image
# itself now carries technology badges (tools/progress_map); the Explorer keeps the ch02-r1 drawing.
SOURCE = "images/advanced-rag/chapter02/explorer-source/advanced_rag_ch02_00_progress_r1.svg"
OUT_SVG = CH / "figures" / "building_blocks.svg"
OUT_JSON = CH / "public_building_blocks.json"

# title text in the original -> (logical id, tier)
BLOCKS = {
    "React / Vercel": ("bb.service.react-vercel", "SERVICE"), "FastAPI": ("bb.service.fastapi", "SERVICE"),
    "LLM API": ("bb.service.llm-api", "SERVICE"), "AgentOps": ("bb.service.agentops", "SERVICE"),
    "LangChain": ("bb.engine.langchain", "ENGINE"), "Retriever": ("bb.engine.retriever", "ENGINE"),
    "Advanced RAG": ("bb.engine.advanced-rag", "ENGINE"), "LangGraph": ("bb.engine.langgraph", "ENGINE"),
    "Checkpoint": ("bb.control.checkpoint", "CONTROL"), "Agent": ("bb.control.agent", "CONTROL"),
    "Harness": ("bb.control.harness", "CONTROL"), "Multi-Agent / MCP": ("bb.control.multi-agent-mcp", "CONTROL"),
    "PDF · Embedding": ("bb.data.pdf-embedding", "DATA_OPS"), "Supabase · pgvector": ("bb.data.supabase-pgvector", "DATA_OPS"),
    "LangSmith": ("bb.data.langsmith", "DATA_OPS"), "GitHub · CI": ("bb.data.github-ci", "DATA_OPS"),
}
LEARNING_BY_STROKE = {"#2976b5": "PREVIOUS", "#c76a10": "CURRENT", "#a6b0bc": "FUTURE"}

# Implementation state of the Chapter 02 reference (independent of the learning colours, plan M03)
IMPLEMENTATION = {
    "bb.service.react-vercel": ("IMPLEMENTED", "React 화면: 질문 입력, 모드 선택, 답변·근거·검증 표시, 실행 방식 비교 패널."),
    "bb.service.fastapi": ("IMPLEMENTED", "POST /api/query, POST /api/lab/modes, 입력 검증, LIVE 승인·인증·한도, 오류 응답."),
    "bb.service.llm-api": ("IMPLEMENTED", "LIVE에서만 질문 임베딩 1회와 Chat 호출 1회. 실제 운영 검증은 미완료(NOT_VERIFIED)."),
    "bb.service.agentops": ("NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "bb.engine.langchain": ("IMPLEMENTED", "오늘의 핵심: ChatPromptTemplate → Chat Model → PydanticOutputParser LCEL 체인, 콜백, 구조화 출력·출처 검증."),
    "bb.engine.retriever": ("PARTIAL", "Chapter 01의 Top-4 검색을 그대로 사용한다. 검색기 고도화는 Chapter 03~04 범위."),
    "bb.engine.advanced-rag": ("NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "bb.engine.langgraph": ("NOT_IMPLEMENTED", "Chapter 05 범위. Chapter 02 코드는 LangGraph를 사용하지 않는다."),
    "bb.control.checkpoint": ("NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "bb.control.agent": ("NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "bb.control.harness": ("NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "bb.control.multi-agent-mcp": ("NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "bb.data.pdf-embedding": ("PARTIAL", "질문 임베딩만 이 Chapter에서 실행(LIVE). 문서 적재는 Chapter 01에서 실행한 이전 단계."),
    "bb.data.supabase-pgvector": ("IMPLEMENTED", "LIVE에서 개인 스키마 접속·신원 확인·벡터 검색(읽기 전용)."),
    "bb.data.langsmith": ("PARTIAL", "서버 경로는 항상 OFF. 승인된 합성 Trace 스크립트만 별도로 존재."),
    "bb.data.github-ci": ("PARTIAL", "오프라인 검증 스크립트와 CI 정의가 있으나 원격 CI 실행은 미검증(NOT_VERIFIED). 실행 흐름 단계가 아니다."),
}

BLOCK_RE = re.compile(r'(<rect x="(\d+)" y="(\d+)" width="246" height="80" rx="10" fill="(#[0-9a-f]{6})" '
                      r'stroke="(#[0-9a-f]{6})" stroke-width="[\d.]+"/>)(<text [^>]*>([^<]*)</text>)(<text [^>]*>([^<]*)</text>)')


def build_ch02():
    raw = (ROOT / SOURCE).read_bytes()
    src = raw.decode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    blocks, seen = [], set()

    def wrap(m):
        rect, x, y, _fill, stroke, t1, title, t2, sub = m.groups()
        block_id, tier = BLOCKS[title]
        seen.add(title)
        learning = LEARNING_BY_STROKE[stroke]
        impl, note = IMPLEMENTATION[block_id]
        blocks.append({"block_id": block_id, "label": title, "sublabel": sub, "tier": tier, "learning_state": learning,
                       "implementation_state": impl, "implementation_note": note,
                       "svg_anchor": {"x": int(x), "y": int(y), "width": 246, "height": 80}})
        return (f'<g class="ax-block" data-block-id="{block_id}" data-learning="{learning}" '
                f'tabindex="0" role="button" aria-label="{title} — {sub}">{rect}{t1}{t2}'
                f'<rect class="ax-hl" x="{x}" y="{y}" width="246" height="80" rx="10" fill="none" stroke="none"/></g>')

    out, n = BLOCK_RE.subn(wrap, src)
    if n != 16 or seen != set(BLOCKS):
        raise SystemExit(f"expected 16 blocks, matched {n}: missing {set(BLOCKS) - seen}")
    out = out.replace("<svg ", '<svg class="ax-blocks-svg" data-generated-from="' + SOURCE + '" ', 1)
    meta = {"schema_version": "1.0.0", "chapter_id": "ch02", "release_id": "ch02-r1",
            "svg_source": {"path": SOURCE, "sha256": sha},
            "generated_svg": {"path": "architecture/chapter02/figures/building_blocks.svg",
                              "sha256": hashlib.sha256(out.encode("utf-8")).hexdigest()},
            "blocks": blocks}
    return out, meta


# ---------------------------------------------------------------- Chapter 03 (Indexing / Query figure)
CH3_SOURCE = "images/advanced-rag/chapter03/ch03_01_architecture.svg"
CH3 = ROOT / "architecture" / "chapter03"
# first title line in the original -> (logical id, tier, implementation state, note)
CH3_BLOCKS = {
    "승인 문서 목록 (ADM)": ("bb.indexing.adm", "DATA_OPS", "IMPLEMENTED",
                       "승인 문서 목록: 문서 키·SHA-256·쪽 수와 임베딩·DB 저장 허용 여부를 적재 전에 확인한다."),
    "PDF Loader · load_pdf": ("bb.indexing.loader", "DATA_OPS", "IMPLEMENTED",
                              "승인 파서로 쪽별 텍스트를 읽고 문서 품질 상태를 함께 돌려준다."),
    "품질 Gate": ("bb.indexing.quality-gate", "DATA_OPS", "IMPLEMENTED",
                "문서 품질 판정과 청크 품질 Gate. 실패하면 QUALITY_BLOCKED이며 임베딩하지 않는다."),
    "Document": ("bb.indexing.document", "DATA_OPS", "IMPLEMENTED", "쪽 단위 LangChain Document (본문 + 출처 metadata)."),
    "RecursiveCharacter": ("bb.indexing.splitter", "DATA_OPS", "IMPLEMENTED",
                           "chunk 1000 / overlap 200으로 나누고 결정적 chunk_id를 붙인다."),
    "토큰 · 비용 Gate": ("bb.indexing.token-gate", "DATA_OPS", "IMPLEMENTED",
                     "승인 토큰·예상 요청 수·비용 상한 확인. DRY_RUN 보고서는 외부 호출 0."),
    "OpenAI Embedding": ("bb.indexing.embedding", "DATA_OPS", "IMPLEMENTED",
                         "실제 적재에서만 청크 배치를 임베딩한다. 운영 검증은 NOT_VERIFIED."),
    "register_v2 → store_v2": ("bb.indexing.v2-write", "DATA_OPS", "IMPLEMENTED",
                               "Indexer 역할로 SQL 함수만 호출한다. DUPLICATE·VERSION_CHANGE_DEFERRED는 임베딩 전에 멈춘다."),
    "Supabase": ("bb.storage.supabase-v2", "DATA_OPS", "IMPLEMENTED",
                 "v2 문서·예상 청크·청크 테이블. 두 파이프라인은 SQL 함수로만 이 저장소에서 만난다."),
    "React UI": ("bb.query.react-ui", "SERVICE", "IMPLEMENTED", "질문 입력, 모드 선택, FIXTURE 근거 묶음·Context 정책 선택."),
    "FastAPI · query()": ("bb.query.fastapi", "SERVICE", "IMPLEMENTED", "POST /api/query, 입력 검증, LIVE 승인·인증·한도, 오류 응답."),
    "retrieve()": ("bb.query.retrieve", "ENGINE", "IMPLEMENTED", "모드별 검색 진입점. FIXTURE·LIVE는 Retriever.invoke()를 거친다."),
    "RowsRetriever": ("bb.query.rows-retriever", "ENGINE", "IMPLEMENTED", "BaseRetriever 구현. invoke() 안에서 검색 함수를 부르고 검색 행 ↔ Document 변환과 콜백을 기록한다."),
    "질문 Embedding + match_v2": ("bb.query.embedding-match", "ENGINE", "IMPLEMENTED",
                                 "RowsRetriever.invoke() 안에서 실행된다. LIVE에서만 Query 역할 접속 → 질문 임베딩 → match_v2 Top-4 (유사도 임계값 없음)."),
    "build_context": ("bb.query.context", "ENGINE", "IMPLEMENTED", "all / dedupe / budget(120자·2건) 정책. 근거 0건이면 모델 호출 0."),
    "LCEL": ("bb.query.lcel", "ENGINE", "IMPLEMENTED", "Prompt → Chat Model → PydanticOutputParser만 체인이다. Retriever·Context는 query()가, 출처 검증은 generate_answer()가 체인 실행 뒤에 체인 밖에서 호출한다."),
    "validate_sources": ("bb.query.validate-sources", "ENGINE", "IMPLEMENTED", "모델에 전달한 Context evidence 기준으로 UNKNOWN_SOURCE · CITATION_CONTRACT를 검사한다. Context에서 빠진 후보 인용도 UNKNOWN_SOURCE."),
    "답변 또는 보류 → React": ("bb.query.answer", "SERVICE", "IMPLEMENTED", "답변 또는 보류 문구, 근거, 검증 결과, retrieval 요약 표시."),
}
CH3_LEARNING_BY_BADGE = {"Ch03 신규": "CURRENT", "Ch02 유지": "PREVIOUS"}
CH3_SUBLABEL = {"bb.storage.supabase-v2": "v2 테이블 · SQL 함수로만 읽기·쓰기",
                "bb.query.lcel": "Prompt → Chat Model → PydanticOutputParser",
                "bb.indexing.adm": "적재 전 승인 기준", "bb.query.answer": "React 화면 표시"}
CH3_BADGES_INSIDE = {"bb.storage.supabase-v2"}
CH3_LEARNING_NO_BADGE = {"bb.indexing.adm": "CURRENT", "bb.query.answer": "PREVIOUS"}
TEXT = r'<text [^>]*>[^<]*</text>'
BADGE = r'<rect x="\d+" y="\d+" width="86" height="24" rx="12" fill="#[0-9a-f]{6}"(?: stroke="#[0-9a-f]{6}" stroke-width="[\d.]+")?/>' + TEXT
CH3_BLOCK_RE = re.compile(r'(<rect x="(\d+)" y="(\d+)" width="(300|192)" height="(\d+)" rx="1[24]" fill="#[0-9a-f]{6}" '
                          r'stroke="#[0-9a-f]{6}" stroke-width="[\d.]+"/>)((?:' + BADGE + '|' + TEXT + r')+)')


def build_ch03():
    raw = (ROOT / CH3_SOURCE).read_bytes()
    src = raw.decode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    blocks, seen = [], set()

    def wrap(m):
        rect, x, y, w, h, body = m.groups()
        texts = re.findall(r'<text [^>]*>([^<]*)</text>', body)
        badge = next((t for t in texts if t in CH3_LEARNING_BY_BADGE), None)
        lines = [t for t in texts if t != badge]
        title = lines[0]
        block_id, tier, impl, note = CH3_BLOCKS[title]
        seen.add(title)
        learning = CH3_LEARNING_BY_BADGE[badge] if badge else CH3_LEARNING_NO_BADGE[block_id]
        label = " ".join(lines[:2]) if title in ("RecursiveCharacter", "register_v2 → store_v2", "Supabase") else title
        anchor = {"x": int(x), "y": int(y), "width": int(w), "height": int(h)}
        if block_id not in CH3_BADGES_INSIDE:
            # short blocks: the text reaches the bottom edge, so the engine's status badges go in a row
            # just below the block (left side, clear of the centre arrow and the lecture badges on the right)
            anchor.update(badge_x=int(x) + 4, badge_y=int(y) + int(h) + 4)
        sub = CH3_SUBLABEL.get(block_id) or " · ".join(lines[2:] if label != title else lines[1:]) or (badge or "")
        blocks.append({"block_id": block_id, "label": label, "sublabel": sub, "tier": tier, "learning_state": learning,
                       "implementation_state": impl, "implementation_note": note,
                       "svg_anchor": anchor})
        rx = re.search(r'rx="(\d+)"', rect).group(1)
        aria = label + (" — " + badge if badge else "")
        return (f'<g class="ax-block" data-block-id="{block_id}" data-learning="{learning}" '
                f'tabindex="0" role="button" aria-label="{aria}">{rect}{body}'
                f'<rect class="ax-hl" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="none" stroke="none"/></g>')

    out, n = CH3_BLOCK_RE.subn(wrap, src)
    if n != len(CH3_BLOCKS) or seen != set(CH3_BLOCKS):
        raise SystemExit(f"expected {len(CH3_BLOCKS)} blocks, matched {n}: missing {set(CH3_BLOCKS) - seen}")
    out = out.replace("<svg ", '<svg class="ax-blocks-svg" data-generated-from="' + CH3_SOURCE + '" ', 1)
    meta = {"schema_version": "1.0.0", "chapter_id": "ch03", "release_id": "ch03-r1",
            "svg_source": {"path": CH3_SOURCE, "sha256": sha},
            "generated_svg": {"path": "architecture/chapter03/figures/building_blocks.svg",
                              "sha256": hashlib.sha256(out.encode("utf-8")).hexdigest()},
            "blocks": blocks}
    return out, meta


# ---------------------------------------------------------------- Chapter 04 (progress map + supplement band)
# The lecture's Chapter 04 map is the 16-block progress map (with technology badges). It predates the Deep
# Agents extension and has no per-technique blocks; the lecture lists them in its PART 00 table instead.
# The Explorer keeps the original drawing byte-for-byte and appends a clearly labelled supplement band, drawn
# here from that table (BM25 ... Agent Guard, plus the earlier-chapter blocks Chapter 04 reuses).
# To move to a dedicated Chapter 04 architecture figure later, change CH4_SOURCE and replace the wrapper for
# that figure's blocks (as build_ch03 does); the logical block ids below can stay the same.
CH4_SOURCE = "images/advanced-rag/chapter04/advanced_rag_ch04_00_progress.svg"
CH4 = ROOT / "architecture" / "chapter04"
CH4_PROGRESS = {   # title in the original -> (logical id, tier, implementation state, note)
    "React / Vercel": ("bb.service.react-vercel", "SERVICE", "PARTIAL",
                       "이전 Chapter 화면을 그대로 쓴다. Chapter 04 공개 합성 실습(비교 실습 파일·Deep Agents)은 화면 없이 터미널에서 실행한다."),
    "FastAPI": ("bb.service.fastapi", "SERVICE", "PARTIAL",
                "API 계약은 이전 Chapter와 같다. 공개 합성 실습은 API를 거치지 않는다(교수자 Reference만 retrieval_profile을 받는다)."),
    "LLM API": ("bb.service.llm-api", "SERVICE", "PARTIAL",
                "공개 합성 실습은 모델을 호출하지 않는다(FIXTURE 대본 모델). Deep Agents LIVE는 기본 OFF이며 운영 검증은 NOT_VERIFIED."),
    "AgentOps": ("bb.service.agentops", "SERVICE", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "LangChain": ("bb.engine.langchain", "ENGINE", "IMPLEMENTED",
                  "Deep Agents 경로의 답변 생성은 Chapter 02 방식 LCEL(ChatPromptTemplate | Chat Model | PydanticOutputParser)이다."),
    "Retriever": ("bb.engine.retriever", "ENGINE", "PARTIAL",
                  "Chapter 03 Retriever를 대신해 합성 corpus 위의 bm25()·vector() 함수로 검색한다."),
    "Advanced RAG": ("bb.engine.advanced-rag", "ENGINE", "IMPLEMENTED",
                     "오늘의 핵심: 검색 전 필터 → BM25·Vector → RRF → Rewriting·Reranking → Top-K → 근거 충분성 → 답변 또는 보류."),
    "LangGraph": ("bb.engine.langgraph", "ENGINE", "NOT_IMPLEMENTED",
                  "Chapter 05 범위. deepagents가 내부적으로 그래프를 만들지만 Chapter 04 Advanced RAG 런타임은 LangGraph로 실행을 제어하지 않는다."),
    "Checkpoint": ("bb.control.checkpoint", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "Agent": ("bb.control.agent", "CONTROL", "PARTIAL",
              "Chapter 04 확장(Deep Agents, PART 05)으로 미리 본다. 원본 그림은 확장 이전에 만들어 회색(후속 학습)이다."),
    "Harness": ("bb.control.harness", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위. 실행 한도·Guard는 Deep Agents 확장에서 일부 다룬다."),
    "Multi-Agent / MCP": ("bb.control.multi-agent-mcp", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "PDF · Embedding": ("bb.data.pdf-embedding", "DATA_OPS", "PARTIAL",
                        "실제 PDF 인덱싱은 Chapter 03 경로(교수자)다. 공개 합성 실습의 '벡터'는 낱말→개념 합성 벡터이며 Embedding이 아니다."),
    "Supabase · pgvector": ("bb.data.supabase-pgvector", "DATA_OPS", "PARTIAL",
                            "Chapter 03에서 적재한 v2 저장소. 공개 합성 실습은 DB를 쓰지 않는다(DB 읽기·쓰기 0)."),
    "LangSmith": ("bb.data.langsmith", "DATA_OPS", "NOT_IMPLEMENTED",
                  "공개 합성 실습은 Trace를 보내지 않는다(LANGSMITH_TRACING=false). 강의안 B6만 승인 시 별도 실행."),
    "GitHub · CI": ("bb.data.github-ci", "DATA_OPS", "PARTIAL",
                    "비교 실습 파일·Deep Agents 예제의 로컬 회귀 테스트가 있다. 원격 CI 실행은 NOT_VERIFIED. 실행 흐름 단계가 아니다."),
}
CH4_PROGRESS_RE = re.compile(r'<g class="block" data-block="([^"]+)">(<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" '
                             r'rx="10" fill="#[0-9a-f]{6}" stroke="(#[0-9a-f]{6})" stroke-width="[\d.]+"/>)'
                             r'<text [^>]*>([^<]*)</text><text [^>]*>([^<]*)</text>(?:<g class="type-badge" [^>]*>.*?</g>)?</g>')
# supplement band: (row label, row sublabel, dashed?, [(block id, tier, learning, title, sublabel, impl, note)])
CH4_ROWS = [
    ("검색 전략", "Ch04 · PART 01", False, [
        ("bb.retrieval.bm25", "ENGINE", "CURRENT", "BM25", "키워드 점수 · tokens()", "IMPLEMENTED",
         "tokens()로 조사 일부를 떼고 BM25(k1=1.5, b=0.75) 점수를 계산한다. 정확한 코드·숫자에 강하다."),
        ("bb.retrieval.vector", "ENGINE", "CURRENT", "Vector Search", "합성 개념 코사인", "IMPLEMENTED",
         "낱말→개념 0/1 합성 벡터의 코사인. 실제 의미 Embedding이 아니며 코드·숫자를 구분하지 못한다."),
        ("bb.retrieval.hybrid", "ENGINE", "CURRENT", "Hybrid Search", "Vector + BM25", "IMPLEMENTED",
         "두 검색기의 순위 목록을 함께 쓴다. 한쪽의 오답도 함께 섞일 수 있다."),
        ("bb.retrieval.rrf", "ENGINE", "CURRENT", "RRF", "순위 결합 1/(60+r)", "IMPLEMENTED",
         "점수가 아니라 순위를 합친다(c=60). 같은 목록 안의 중복은 한 번만 센다. RRF 점수는 확률이 아니다."),
        ("bb.retrieval.metadata-filter", "ENGINE", "CURRENT", "Metadata Filtering", "검색 전 · 활성 판 · 역할", "IMPLEMENTED",
         "allowed(): 활성 판이고 역할이 worker인 문서만 검색 후보가 된다. ch03_like 프로필만 필터를 건너뛴다."),
    ]),
    ("품질 · 근거 · 평가", "Ch04 · PART 02·03·06", False, [
        ("bb.retrieval.rewrite", "ENGINE", "CURRENT", "Query Rewriting", "등록 검색어 덧붙이기", "IMPLEMENTED",
         "원 질문을 보존하고 등록된 검색어만 덧붙인다. 부정·숫자가 있으면 바꾸지 않는다. LLM 재작성이 아니다."),
        ("bb.retrieval.rerank", "ENGINE", "CURRENT", "Reranking", "개념 · 코드 일치 재정렬", "IMPLEMENTED",
         "이미 확보한 후보의 순서만 바꾼다(안정 정렬). Cross-Encoder가 아니다."),
        ("bb.evidence.sufficiency", "ENGINE", "CURRENT", "Evidence Sufficiency", "근거 충분성 7상태", "IMPLEMENTED",
         "verify(): 부정·모호 질문 확인 → 주입 문서 제외 → facet별 근거·값·상충 확인 → SUFFICIENT 등 7가지 상태. 실패하면 모델 호출 전에 보류한다."),
        ("bb.evidence.answer-validation", "ENGINE", "CURRENT", "Answer Validation", "출처 · 값 검토", "PARTIAL",
         "Deep Agents 경로는 실행기 재검증과 review_answer(인용·값 검토)를 거친다. 비교 실습 파일은 근거 문장을 그대로 답한다."),
        ("bb.evaluation.metrics", "DATA_OPS", "CURRENT", "Evaluation", "Hit · MRR · nDCG", "IMPLEMENTED",
         "metrics()·compare(): 정답 근거가 있는 7문항으로 검색 지표, 11문항으로 상태·보류 정확도를 계산한다(합성 값)."),
    ]),
    ("Deep Agents 확장", "Ch04 · PART 05", True, [
        ("bb.agent.deep-agents", "CONTROL", "CURRENT", "Deep Agents", "create_deep_agent", "IMPLEMENTED",
         "공식 deepagents 0.7.49 그래프를 FIXTURE 대본 모델로 실행한다(LLM 아님, 외부 호출 0). LIVE는 기본 OFF."),
        ("bb.agent.planning", "CONTROL", "CURRENT", "Planning", "write_todos 1회", "IMPLEMENTED",
         "계획은 한 번만 허용한다. 다시 부르면 ONCE_ONLY로 거부한다."),
        ("bb.agent.tool-calling", "CONTROL", "CURRENT", "Tool Calling", "search · verify · submit", "IMPLEMENTED",
         "search_evidence · verify_evidence · submit_evidence(return_direct=True, 제출하면 실행 종료)."),
        ("bb.agent.subagent", "CONTROL", "CURRENT", "Subagent", "retrieval · verifier", "IMPLEMENTED",
         "task로 retrieval-specialist(검색만)와 evidence-verifier(검증만)에 위임한다."),
        ("bb.agent.guard", "CONTROL", "CURRENT", "Agent Guard", "허용 Tool · 실행 한도", "IMPLEMENTED",
         "GuardMiddleware(허용 Tool·subagent, ONCE_ONLY) + Budget/BudgetCallback(모델 12 · Tool 12 · 검색 4 · 위임 4 · 재검색 2 · 토큰 60,000 · 180초)."),
    ]),
    ("이전 Chapter", "Ch02 · Ch03 재사용", False, [
        ("bb.previous.lcel", "ENGINE", "PREVIOUS", "LCEL · 구조화 출력", "Ch02 답변 체인", "IMPLEMENTED",
         "Chapter 02 방식 LCEL(Prompt | Chat Model | PydanticOutputParser). 근거가 충분할 때만 실행한다."),
        ("bb.previous.citation", "ENGINE", "PREVIOUS", "출처 계약", "Ch02 인용 검증", "PARTIAL",
         "인용 id가 근거 안에 있어야 한다. 비교 실습 파일은 [출처: id] 형식으로 근거 문장을 그대로 인용한다."),
        ("bb.previous.indexing", "DATA_OPS", "PREVIOUS", "Document · Splitter", "Ch03 인덱싱", "PARTIAL",
         "실제 PDF 인덱싱(Loader → 품질 Gate → Splitter → Embedding)은 Chapter 03 경로이며 이 Explorer에서는 설명만 한다."),
        ("bb.previous.vector-store", "DATA_OPS", "PREVIOUS", "Embedding · Vector Store", "Ch03 Supabase v2", "PARTIAL",
         "Chapter 03에서 적재한 저장소. 공개 합성 실습은 DB·Embedding을 쓰지 않는다."),
    ]),
]
CH4_BAND_Y, CH4_ROW_H, CH4_ROW_GAP, CH4_HEIGHT = 720, 104, 8, 1250
STYLE = {"CURRENT": ("#fff0d9", "#c76a10", "2", "#7b3800"), "PREVIOUS": ("#e6f2fc", "#2976b5", "1.4", "#164c78")}
FONT = 'font-family="Pretendard, Noto Sans KR, Malgun Gothic, sans-serif"'


def _esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def supplement_band(number, rows, foot, basis="강의안 PART 00 표"):
    """The supplement band (y >= 720) and its block records. Plain SVG primitives only, no ids, no scripts."""
    parts = [f'<g class="ax-supplement" {FONT} data-supplement="lecture PART 00 table">',
             f'<rect x="0" y="{CH4_BAND_Y}" width="1280" height="{CH4_HEIGHT - CH4_BAND_Y}" fill="#f7f9fc"/>',
             f'<rect x="24" y="{CH4_BAND_Y + 6}" width="1232" height="40" rx="10" fill="#e8eef5"/>',
             f'<text x="40" y="{CH4_BAND_Y + 33}" font-size="19" font-weight="700" fill="#142b43">'
             f'Explorer 보조 띠 — Chapter {number} 세부 빌딩블록 ({basis} 기준)</text>']
    blocks, y = [], CH4_BAND_Y + 54
    for label, sub, dashed, items in rows:
        parts.append(f'<rect x="24" y="{y}" width="1232" height="{CH4_ROW_H}" rx="12" fill="#ffffff" stroke="#e1e7ef"/>')
        parts.append(f'<text x="40" y="{y + 46}" font-size="18" font-weight="700" fill="#142b43">{_esc(label)}</text>')
        parts.append(f'<text x="40" y="{y + 70}" font-size="14" fill="#586575">{_esc(sub)}</text>')
        for i, (bid, tier, learning, title, bsub, impl, note) in enumerate(items):
            x, by, w, h = 200 + i * 212, y + 10, 200, 84
            fill, stroke, sw, ink = STYLE[learning]
            dash = ' stroke-dasharray="7 4"' if dashed else ""
            aria = f"{title} — {bsub}" + (f" (Chapter {number} 확장)" if dashed else "")
            parts.append(f'<g class="ax-block" data-block-id="{bid}" data-learning="{learning}" tabindex="0" role="button" '
                         f'aria-label="{_esc(aria)}"><rect x="{x}" y="{by}" width="{w}" height="{h}" rx="10" fill="{fill}" '
                         f'stroke="{stroke}" stroke-width="{sw}"{dash}/>'
                         f'<text x="{x + w // 2}" y="{by + 30}" font-size="18" font-weight="700" fill="{ink}" text-anchor="middle">{_esc(title)}</text>'
                         f'<text x="{x + w // 2}" y="{by + 52}" font-size="14" fill="{ink}" text-anchor="middle">{_esc(bsub)}</text>'
                         f'<rect class="ax-hl" x="{x}" y="{by}" width="{w}" height="{h}" rx="10" fill="none" stroke="none"/></g>')
            blocks.append({"block_id": bid, "label": title, "sublabel": bsub, "tier": tier, "learning_state": learning,
                           "implementation_state": impl, "implementation_note": note,
                           "svg_anchor": {"x": x, "y": by, "width": w, "height": h}})
        y += CH4_ROW_H + CH4_ROW_GAP
    parts.append(f'<text x="40" y="{y + 18}" font-size="14" fill="#586575">{foot}</text>')
    parts.append("</g>")
    return "".join(parts), blocks


def build_progress_chapter(number, source, progress, rows, foot, basis="강의안 PART 00 표"):
    """Progress map (unchanged) + supplement band, for the chapters that share that layout."""
    raw = (ROOT / source).read_bytes()
    src = raw.decode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    blocks, seen = [], set()

    def wrap(m):
        title, rect, x, y, w, h, stroke, t1, sub = m.groups()
        block_id, tier, impl, note = progress[title]
        seen.add(title)
        learning = LEARNING_BY_STROKE[stroke]
        blocks.append({"block_id": block_id, "label": t1, "sublabel": sub, "tier": tier, "learning_state": learning,
                       "implementation_state": impl, "implementation_note": note,
                       "svg_anchor": {"x": int(x), "y": int(y), "width": int(w), "height": int(h)}})
        return (f'<g class="ax-block" data-block-id="{block_id}" data-learning="{learning}" '
                f'tabindex="0" role="button" aria-label="{t1} — {sub}">{m.group(0)}'
                f'<rect class="ax-hl" x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="none" stroke="none"/></g>')

    out, n = CH4_PROGRESS_RE.subn(wrap, src)
    if n != len(progress) or seen != set(progress):
        raise SystemExit(f"expected {len(progress)} blocks, matched {n}: missing {set(progress) - seen}")
    head = '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720" '
    if not out.startswith(head) or not out.endswith("</svg>"):
        raise SystemExit("unexpected progress map SVG header or footer")
    band, extra = supplement_band(number, rows, foot, basis)
    out = ('<svg class="ax-blocks-svg" data-generated-from="' + source + '" data-supplement-from="' + str(CH4_BAND_Y)
           + '" xmlns="http://www.w3.org/2000/svg" width="1280" height="' + str(CH4_HEIGHT) + '" viewBox="0 0 1280 '
           + str(CH4_HEIGHT) + '" ' + out[len(head):-len("</svg>")] + band + "</svg>")
    meta = {"schema_version": "1.0.0", "chapter_id": "ch" + number, "release_id": f"ch{number}-r1",
            "svg_source": {"path": source, "sha256": sha},
            "generated_svg": {"path": f"architecture/chapter{number}/figures/building_blocks.svg",
                              "sha256": hashlib.sha256(out.encode("utf-8")).hexdigest()},
            "blocks": blocks + extra}
    return out, meta


CH4_FOOT = ("보조 띠는 Explorer가 강의안 표로 그린 것이며 강의 그림 원본이 아니다. "
            "주황 = Chapter 04 학습 · 주황 점선 = Chapter 04 확장(Deep Agents) · 파랑 = 이전 Chapter 재사용.")


def build_ch04():
    return build_progress_chapter("04", CH4_SOURCE, CH4_PROGRESS, CH4_ROWS, CH4_FOOT)


# ---------------------------------------------------------------- Chapter 05 (progress map + supplement band)
CH5_SOURCE = "images/advanced-rag/chapter05/advanced_rag_ch05_00_progress.svg"
CH5_PROGRESS = {
    "React / Vercel": ("bb.service.react-vercel", "SERVICE", "PARTIAL", "이전 Chapter 화면을 그대로 쓴다. 공개 실습은 화면 없이 터미널에서 실행한다."),
    "FastAPI": ("bb.service.fastapi", "SERVICE", "PARTIAL", "API 계약은 이전 Chapter와 같다. 공개 실습은 API를 거치지 않고 그래프를 바로 실행한다."),
    "LLM API": ("bb.service.llm-api", "SERVICE", "NOT_IMPLEMENTED", "공개 실습은 모델을 부르지 않는다. 규칙 함수가 답을 만들고 호출 횟수만 센다."),
    "AgentOps": ("bb.service.agentops", "SERVICE", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "LangChain": ("bb.engine.langchain", "ENGINE", "PARTIAL", "교수자 Reference는 생성 Node 안에서 Chapter 02 LCEL 체인을 부른다. 공개 실습은 규칙 함수로 대신한다."),
    "Retriever": ("bb.engine.retriever", "ENGINE", "PARTIAL", "공개 실습은 낱말 겹침으로 검색하는 작은 함수를 쓴다."),
    "Advanced RAG": ("bb.engine.advanced-rag", "ENGINE", "PARTIAL", "활성 판 필터와 근거 충분성 확인을 줄여서 다시 쓴다. Hybrid·RRF·재정렬은 Chapter 04 실습에 있다."),
    "LangGraph": ("bb.engine.langgraph", "ENGINE", "IMPLEMENTED", "오늘의 핵심: State, Reducer, Node, 고정 Edge, compile, invoke, stream으로 두 그래프를 만든다."),
    "Checkpoint": ("bb.control.checkpoint", "CONTROL", "NOT_IMPLEMENTED", "Chapter 06 범위. 오늘의 State는 실행이 끝나면 사라진다."),
    "Agent": ("bb.control.agent", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위. Chapter 04의 Deep Agent와는 차이만 비교한다."),
    "Harness": ("bb.control.harness", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위. 재시도 정책은 아직 없다."),
    "Multi-Agent / MCP": ("bb.control.multi-agent-mcp", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "PDF · Embedding": ("bb.data.pdf-embedding", "DATA_OPS", "PARTIAL", "Indexing Graph의 순서를 합성 파일로 보여 준다. 실제 PDF와 Embedding은 쓰지 않는다."),
    "Supabase · pgvector": ("bb.data.supabase-pgvector", "DATA_OPS", "NOT_IMPLEMENTED", "공개 실습은 DB에 연결하지 않는다. 저장소는 메모리다."),
    "LangSmith": ("bb.data.langsmith", "DATA_OPS", "NOT_IMPLEMENTED", "강의 STEP 01에서 추적 환경변수를 false로 두고 실행한다. Node별 기록은 State의 trace로 본다."),
    "GitHub · CI": ("bb.data.github-ci", "DATA_OPS", "PARTIAL", "실습 파일과 점검 실행기의 회귀 테스트가 있다. 실행 흐름 단계가 아니다."),
}
CH5_ROWS = [
    ("그래프 구성", "Ch05 · PART 01·02", False, [
        ("bb.graph.state", "ENGINE", "CURRENT", "State", "Node 사이에 전달", "IMPLEMENTED", "Node가 주고받는 값의 모음이다. 입력, 내부, 출력 필드를 구분한다."),
        ("bb.graph.reducer", "ENGINE", "CURRENT", "Reducer", "덮어쓰기 · 이어 붙이기", "IMPLEMENTED", "기본은 덮어쓰기다. trace만 operator.add로 이어 붙인다."),
        ("bb.graph.node", "ENGINE", "CURRENT", "Node", "바꿀 키만 반환", "IMPLEMENTED", "State를 읽고 바꿀 키만 담은 dict를 돌려주는 함수다."),
        ("bb.graph.edge", "ENGINE", "CURRENT", "Edge", "고정된 다음 단계", "IMPLEMENTED", "add_edge로 순서를 고정한다. 조건부 Edge는 Chapter 06에서 다룬다."),
        ("bb.graph.compile", "ENGINE", "CURRENT", "compile · invoke", "만들기와 실행 분리", "IMPLEMENTED", "한 번 compile한 그래프를 요청마다 새 State로 실행한다."),
    ]),
    ("두 Workflow", "Ch05 · PART 02~04", False, [
        ("bb.workflow.indexing", "ENGINE", "CURRENT", "Indexing Graph", "Node 6개", "IMPLEMENTED", "파일 확인부터 저장 뒤 재계수까지 한 줄로 실행한다."),
        ("bb.workflow.query", "ENGINE", "CURRENT", "Query Graph", "Node 3개", "IMPLEMENTED", "검색, 생성, 검증을 차례로 실행한다."),
        ("bb.workflow.skipped", "ENGINE", "CURRENT", "실패 뒤 SKIPPED", "ERROR를 상태로 기록", "IMPLEMENTED", "실패해도 다음 Node로 간다. 뒤 Node는 업무를 하지 않고 trace만 남긴다."),
        ("bb.workflow.citation-guard", "ENGINE", "CURRENT", "Citation Guard", "선택 근거 안의 인용만", "IMPLEMENTED", "인용과 값이 선택 근거와 맞지 않으면 답을 버리고 보류한다."),
    ]),
    ("비교와 검증", "Ch05 · PART 04·05", False, [
        ("bb.check.failure-matrix", "DATA_OPS", "CURRENT", "Failure Matrix", "기대값 14행", "IMPLEMENTED", "질의 9행과 적재 5행의 기대값을 실행 결과와 비교한다."),
        ("bb.check.equivalence", "DATA_OPS", "CURRENT", "동등성 비교", "직접 실행과 18건", "IMPLEMENTED", "같은 질문을 그래프 없이 실행한 결과와 비교한다. 정확도 비교가 아니다."),
        ("bb.check.mutation", "DATA_OPS", "CURRENT", "Mutation Testing", "변이 7종", "IMPLEMENTED", "코드를 일부러 망가뜨려 매트릭스가 잡아내는지 확인한다."),
    ]),
    ("이전 Chapter", "Ch02~Ch04", False, [
        ("bb.previous.indexing", "DATA_OPS", "PREVIOUS", "문서 · 청크", "Ch03 인덱싱", "PARTIAL", "공개 실습은 합성 문서 6건과 합성 파일 1개를 쓴다."),
        ("bb.previous.retrieval", "ENGINE", "PREVIOUS", "검색 전 필터", "Ch04 검색", "PARTIAL", "활성 판만 검색하는 규칙을 줄여서 다시 쓴다."),
        ("bb.previous.evidence", "ENGINE", "PREVIOUS", "근거 충분성", "Ch04 검증", "PARTIAL", "공개 실습은 네 가지 상태로 줄여서 쓴다."),
        ("bb.previous.lcel", "ENGINE", "PREVIOUS", "답변 생성", "Ch02 LCEL 자리", "PARTIAL", "공개 실습에서는 규칙 함수가 대신한다. 실제 LLM이 아니다."),
        ("bb.previous.deep-agents", "CONTROL", "PREVIOUS", "Deep Agents", "Ch04 확장 · 비교 대상", "PARTIAL", "다음 단계를 모델이 고르는 별도 경로다. 오늘의 그래프와 연결하지 않는다."),
    ]),
]
CH5_FOOT = "보조 띠는 Explorer가 강의안 표로 그린 것이며 강의 그림 원본이 아니다. 주황 = Chapter 05 학습 · 파랑 = 이전 Chapter."


def build_ch05():
    return build_progress_chapter("05", CH5_SOURCE, CH5_PROGRESS, CH5_ROWS, CH5_FOOT, "강의안")


# ---------------------------------------------------------------- Chapter 06 (progress map + supplement band)
CH6_SOURCE = "images/advanced-rag/chapter06/advanced_rag_ch06_00_progress.svg"
CH6_PROGRESS = {
    "React / Vercel": ("bb.service.react-vercel", "SERVICE", "PARTIAL", "이전 Chapter 화면을 그대로 쓴다. 공개 실습은 화면 없이 터미널에서 실행한다."),
    "FastAPI": ("bb.service.fastapi", "SERVICE", "PARTIAL", "API 계약은 이전 Chapter와 같다. 공개 실습은 API를 거치지 않고 그래프를 바로 실행한다."),
    "LLM API": ("bb.service.llm-api", "SERVICE", "NOT_IMPLEMENTED", "공개 실습은 모델을 부르지 않는다. 규칙 함수가 답을 만들고 호출 횟수만 센다."),
    "AgentOps": ("bb.service.agentops", "SERVICE", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "LangChain": ("bb.engine.langchain", "ENGINE", "PARTIAL", "공개 실습은 Chapter 02의 체인 대신 규칙 함수를 쓴다."),
    "Retriever": ("bb.engine.retriever", "ENGINE", "PARTIAL", "공개 실습은 낱말 겹침으로 검색하는 작은 함수를 쓴다."),
    "Advanced RAG": ("bb.engine.advanced-rag", "ENGINE", "PARTIAL", "근거 충분성 확인을 줄여서 다시 쓴다. 그 결과가 조건 Edge의 기준이 된다."),
    "LangGraph": ("bb.engine.langgraph", "ENGINE", "IMPLEMENTED", "Chapter 05의 고정 그래프를 이어받아 조건 Edge와 Command로 경로를 나눈다."),
    "Checkpoint": ("bb.control.checkpoint", "CONTROL", "IMPLEMENTED", "오늘의 핵심: 단계마다 State를 저장하고, 사람의 결정을 기다렸다가 이어서 실행한다. 저장은 메모리에만 한다."),
    "Agent": ("bb.control.agent", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위. 오늘은 코드로 정한 규칙이 다음 단계를 고른다."),
    "Harness": ("bb.control.harness", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위. 재시도 정책은 아직 없다."),
    "Multi-Agent / MCP": ("bb.control.multi-agent-mcp", "CONTROL", "NOT_IMPLEMENTED", "후속 Chapter 범위."),
    "PDF · Embedding": ("bb.data.pdf-embedding", "DATA_OPS", "PARTIAL", "합성 파일로 적재 순서를 보여 준다. 실제 PDF와 Embedding은 쓰지 않는다."),
    "Supabase · pgvector": ("bb.data.supabase-pgvector", "DATA_OPS", "NOT_IMPLEMENTED", "공개 실습은 DB에 연결하지 않는다. 저장소와 Checkpoint는 메모리다."),
    "LangSmith": ("bb.data.langsmith", "DATA_OPS", "NOT_IMPLEMENTED", "추적을 끄고 실행한다. Node별 기록은 State의 trace로 본다."),
    "GitHub · CI": ("bb.data.github-ci", "DATA_OPS", "PARTIAL", "실습 파일과 점검 실행기의 회귀 테스트가 있다. 실행 흐름 단계가 아니다."),
}
CH6_ROWS = [
    ("분기와 승인", "Ch06 · PART 01·04", False, [
        ("bb.control.conditional-edge", "CONTROL", "CURRENT", "Conditional Edge", "State로 경로 선택", "IMPLEMENTED", "add_conditional_edges로 State에 따라 다음 Node를 고른다."),
        ("bb.control.router", "CONTROL", "CURRENT", "Router", "다음 이름만 반환", "IMPLEMENTED", "State를 읽고 다음 Node의 이름만 돌려준다. State를 바꾸지 않는다."),
        ("bb.control.command", "CONTROL", "CURRENT", "Command", "갱신과 이동을 함께", "IMPLEMENTED", "Node가 State 갱신과 다음 Node를 함께 돌려준다. 고정 Edge를 취소하지는 않는다."),
        ("bb.approval.interrupt", "CONTROL", "CURRENT", "interrupt()", "멈추고 기다리기", "IMPLEMENTED", "그래프를 멈추고 사람의 결정을 기다린다. 재개하면 Node를 첫 줄부터 다시 실행한다."),
        ("bb.approval.decision", "CONTROL", "CURRENT", "승인 판정", "결정 · 만료 · 지문", "IMPLEMENTED", "결정이 True이고, 만료 전이며, 승인을 요청한 내용과 지금 내용의 지문이 같을 때만 저장한다."),
    ]),
    ("State와 Thread", "Ch06 · PART 02·03", False, [
        ("bb.state.checkpoint", "CONTROL", "CURRENT", "Checkpoint", "단계마다 State 저장", "IMPLEMENTED", "InMemorySaver를 쓴다. 프로세스가 끝나면 사라진다."),
        ("bb.state.thread", "CONTROL", "CURRENT", "Thread", "대화 · 작업별 State", "IMPLEMENTED", "thread_id마다 State를 따로 저장한다."),
        ("bb.state.owner", "CONTROL", "CURRENT", "소유자 확인", "실행 전 검사", "IMPLEMENTED", "thread_id를 알아도 주인이 아니면 열 수 없다. 합성 이름 비교이며 로그인이 아니다."),
        ("bb.state.turn-reset", "CONTROL", "CURRENT", "턴 초기화", "이전 값 비우기", "IMPLEMENTED", "새 질문을 시작할 때 이전 턴의 근거와 답을 비운다. 이력은 남긴다."),
    ]),
    ("비교와 검증", "Ch06 · PART 01·05", False, [
        ("bb.check.equivalence", "DATA_OPS", "CURRENT", "고정 · 조건 비교", "9건", "IMPLEMENTED", "같은 처리 함수를 고정 Edge와 조건 Edge로 연결해 결과와 방문 Node 수를 비교한다."),
        ("bb.check.failure-matrix", "DATA_OPS", "CURRENT", "Failure Matrix", "기대값 20행", "IMPLEMENTED", "질의, 여러 턴, Thread, 적재의 기대값을 실행 결과와 비교한다."),
        ("bb.check.mutation", "DATA_OPS", "CURRENT", "Mutation Testing", "변이 8종", "IMPLEMENTED", "규칙을 일부러 망가뜨려 매트릭스가 잡아내는지 확인한다."),
    ]),
    ("이전 Chapter", "Ch02~Ch05", False, [
        ("bb.previous.graph", "ENGINE", "PREVIOUS", "State · Node · Edge", "Ch05 고정 그래프", "IMPLEMENTED", "Node가 바꿀 키만 돌려주는 규칙과 trace Reducer를 그대로 쓴다."),
        ("bb.previous.evidence", "ENGINE", "PREVIOUS", "근거 충분성", "Ch04 검증", "PARTIAL", "공개 실습은 네 가지 상태로 줄여서 쓴다."),
        ("bb.previous.answer", "ENGINE", "PREVIOUS", "답변 생성", "Ch02 LCEL 자리", "PARTIAL", "공개 실습에서는 규칙 함수가 대신한다. 실제 LLM이 아니다."),
        ("bb.previous.indexing", "DATA_OPS", "PREVIOUS", "문서 · 청크 · 적재", "Ch03 · Ch05", "PARTIAL", "합성 문서 4건과 합성 파일 1개를 쓴다. 저장소는 메모리다."),
    ]),
]
CH6_FOOT = "보조 띠는 Explorer가 강의안 내용으로 그린 것이며 강의 그림 원본이 아니다. 주황 = Chapter 06 학습 · 파랑 = 이전 Chapter."


def build_ch06():
    return build_progress_chapter("06", CH6_SOURCE, CH6_PROGRESS, CH6_ROWS, CH6_FOOT, "강의안")


CH5 = ROOT / "architecture" / "chapter05"
CH6 = ROOT / "architecture" / "chapter06"
CHAPTERS = {"chapter02": (build_ch02, OUT_SVG, OUT_JSON),
            "chapter03": (build_ch03, CH3 / "figures" / "building_blocks.svg", CH3 / "public_building_blocks.json"),
            "chapter04": (build_ch04, CH4 / "figures" / "building_blocks.svg", CH4 / "public_building_blocks.json"),
            "chapter05": (build_ch05, CH5 / "figures" / "building_blocks.svg", CH5 / "public_building_blocks.json"),
            "chapter06": (build_ch06, CH6 / "figures" / "building_blocks.svg", CH6 / "public_building_blocks.json")}
build = build_ch02  # backwards-compatible name


def main():
    only = sys.argv[sys.argv.index("--chapter") + 1] if "--chapter" in sys.argv else None
    targets = [only] if only else list(CHAPTERS)
    ok_all, summary = True, {}
    for name in targets:
        fn, out_svg, out_json = CHAPTERS[name]
        out, meta = fn()
        text = json.dumps(meta, ensure_ascii=False, indent=1) + "\n"
        if "--check" in sys.argv:
            ok = (out_svg.exists() and out_json.exists() and out_svg.read_text(encoding="utf-8") == out
                  and out_json.read_text(encoding="utf-8") == text)
            ok_all &= ok
            summary[name] = "UP_TO_DATE" if ok else "STALE"
            continue
        out_svg.parent.mkdir(parents=True, exist_ok=True)
        out_svg.write_text(out, encoding="utf-8", newline="\n")
        out_json.write_text(text, encoding="utf-8", newline="\n")
        summary[name] = {"blocks": len(meta["blocks"]), "source_sha256": meta["svg_source"]["sha256"]}
    if "--check" in sys.argv:
        print(("BLOCK_SVG_UP_TO_DATE " if ok_all else "BLOCK_SVG_STALE: run build_block_svg.py ") + json.dumps(summary))
        return 0 if ok_all else 1
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
