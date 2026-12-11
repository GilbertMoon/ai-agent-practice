"""Generate the Explorer's interactive Building Block SVG from the lecture SVG (plan §6.3 option B).

The original lecture SVG is never modified. Each block (rect + title + subtitle) is wrapped in
<g class="ax-block" data-block-id="..."> without changing any original element, so the drawing is
pixel-identical while overlays are hidden. The source SHA-256 is recorded so a changed original
fails validation until this script is re-run.

Chapter 02 wraps the 16 progress-map blocks; Chapter 03 wraps the 18 blocks of the Indexing/Query
architecture figure (block rect + its texts + its "Ch02 유지"/"Ch03 신규" badge, if any).

usage: python architecture/scripts/build_block_svg.py [--check] [--chapter chapter02|chapter03]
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


CHAPTERS = {"chapter02": (build_ch02, OUT_SVG, OUT_JSON),
            "chapter03": (build_ch03, CH3 / "figures" / "building_blocks.svg", CH3 / "public_building_blocks.json")}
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
