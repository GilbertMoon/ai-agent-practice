"""Generate the Explorer's interactive Building Block SVG from the lecture SVG (plan §6.3 option B).

The original lecture SVG is never modified. Each block (rect + title + subtitle) is wrapped in
<g class="ax-block" data-block-id="..."> without changing any original element, so the drawing is
pixel-identical while overlays are hidden. The source SHA-256 is recorded so a changed original
fails validation until this script is re-run.

usage: python architecture/scripts/build_block_svg.py [--check]
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CH = ROOT / "architecture" / "chapter02"
SOURCE = "images/advanced-rag/chapter02/advanced_rag_ch02_00_progress.svg"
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


def build():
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


def main():
    out, meta = build()
    text = json.dumps(meta, ensure_ascii=False, indent=1) + "\n"
    if "--check" in sys.argv:
        ok = OUT_SVG.read_text(encoding="utf-8") == out and OUT_JSON.read_text(encoding="utf-8") == text
        print("BLOCK_SVG_UP_TO_DATE" if ok else "BLOCK_SVG_STALE: run build_block_svg.py")
        return 0 if ok else 1
    OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUT_SVG.write_text(out, encoding="utf-8", newline="\n")
    OUT_JSON.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"blocks": len(meta["blocks"]), "source_sha256": meta["svg_source"]["sha256"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
