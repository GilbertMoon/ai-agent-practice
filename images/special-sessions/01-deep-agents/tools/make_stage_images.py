"""SS01 Deep Agents 수업 그림(STAGE 2~4·전체·심화) 생성기. 표준 라이브러리만 쓴다.

    python make_stage_images.py              # SVG만 다시 만든다
    python make_stage_images.py --png        # SVG + PNG(Chrome/Edge headless 스크린샷, 1920x1080)
    python make_stage_images.py --png --only stage03

스타일은 setup/ 그림 9종(연한 배경, 흰 카드 + 왼쪽 색 막대, 아래 남색 CHECK 띠)을 따른다.
그림 속 함수·도구·상태·이벤트 이름은 starter-kit 코드(backend/app, frontend/src)의 실제 이름이다.
글자 폭은 추정값으로 검사해 넘치면 경고를 출력한다(최종 확인은 PNG를 눈으로 본다).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent          # images/special-sessions/01-deep-agents
W, H = 1920, 1080
FONT = "Noto Sans KR, Noto Sans CJK KR, Malgun Gothic, sans-serif"
MONO = "Consolas, D2Coding, Malgun Gothic, monospace"

BG = "#F0F5F8"
NAVY = "#102C46"
TEXT2 = "#3D5468"
MUTED = "#54758C"
LINE = "#C9D6E0"
FAINT = "#8AA0B2"

STAGES = {
    "1": ("#2059AC", "#EAF0FA", "S1 지식·검색"),
    "2": ("#7046A0", "#F3EEF9", "S2 Deep Agent"),
    "3": ("#B4530F", "#FBF0E8", "S3 개인 에이전트"),
    "4": ("#00796D", "#E3F3F1", "S4 제품화"),
    "A": ("#866300", "#FAF3DE", "심화(선택)"),
}
DEC = {"ACTION": "#C0392B", "SILENT": "#5F7584", "HOLD": "#9A6700"}
OK = "#2E7D32"
WARNINGS: list[str] = []


# ------------------------------------------------------------------ 글자 폭 추정
def tw(s: str, size: float, mono: bool = False, bold: bool = False) -> float:
    w = 0.0
    for ch in s:
        o = ord(ch)
        if 0xAC00 <= o <= 0xD7A3 or 0x3130 <= o <= 0x318F:
            w += 1.0 if mono else 0.93
        elif mono:
            w += 0.55
        elif ch.isupper():
            w += 0.64
        elif ch.islower():
            w += 0.53
        elif ch.isdigit():
            w += 0.56
        elif ch == " ":
            w += 0.26
        elif ch in ".,:;'|!()[]{}/\\\"`":
            w += 0.32
        elif ch in "→←↑↓·":
            w += 0.9 if ch != "·" else 0.4
        elif ch in "①②③④⑤⑥⑦⑧⑨":
            w += 1.0
        else:
            w += 0.6
    return w * size * (1.05 if bold else 1.0)


class Fig:
    def __init__(self, name: str, stage: str, num: str, title: str, subtitle: str, check: str):
        self.name, self.stage = name, stage
        self.color, self.tint, _ = STAGES[stage if stage in STAGES else "4"]
        self.el: list[str] = []
        self.markers: dict[str, str] = {}
        self._header(num, title, subtitle)
        self._check(check)

    # ---------------- 기본 요소
    def marker(self, color: str) -> str:
        if color not in self.markers:
            mid = f"m{len(self.markers)}"
            self.markers[color] = mid
        return self.markers[color]

    def rect(self, x, y, w, h, fill="white", stroke=None, sw=2, rx=22, dash=None):
        s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.el.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}"{s}{d}/>')

    def text(self, x, y, s, size=26, color=NAVY, bold=False, anchor="start", mono=False, maxw=None, where=""):
        if mono and any(0xAC00 <= ord(ch) <= 0xD7A3 for ch in s):
            mono = False                      # 한글이 섞이면 고정폭 대신 본문 글꼴(자간이 벌어지지 않게)
        if mono:
            size += 1                         # Consolas는 같은 크기에서 작아 보여 1px 키운다
        fam = f' font-family="{MONO}"' if mono else ""
        wt = "700" if bold else "400"
        self.el.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="{color}" font-size="{size}" font-weight="{wt}"'
                       f' text-anchor="{anchor}"{fam} xml:space="preserve">{escape(s)}</text>')
        width = tw(s, size, mono, bold)
        if maxw is not None and width > maxw:
            WARNINGS.append(f"{self.name}: '{s}' 폭 {width:.0f} > {maxw:.0f} {where}")
        if anchor == "start" and x + width > W - 40:
            WARNINGS.append(f"{self.name}: '{s}' 오른쪽 가장자리 넘침")
        return width

    def arrow(self, pts, color=MUTED, sw=5, dash=None, head=True):
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        da = f' stroke-dasharray="{dash}"' if dash else ""
        mk = f' marker-end="url(#{self.marker(color)})"' if head else ""
        self.el.append(f'<path d="{d}" stroke="{color}" stroke-width="{sw}" fill="none" '
                       f'stroke-linejoin="round"{da}{mk}/>')

    def pill(self, x, y, s, size=22, fg="white", bg=NAVY, stroke=None, h=None, pad=16, bold=True,
             anchor="start", mono=False):
        w = tw(s, size, mono, bold) + 2 * pad
        h = h or size * 1.75
        x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
        self.rect(x0, y, w, h, fill=bg, stroke=stroke, rx=h / 2)
        self.text(x0 + w / 2, y + h / 2 + size * 0.36, s, size, fg, bold, "middle", mono)
        return w

    def label(self, x, y, s, color=NAVY, size=23, anchor="start", bold=True, bg=BG):
        """선 위·옆에 쓰는 짧은 설명. 배경 사각형으로 선과 겹쳐도 읽히게 한다."""
        w = tw(s, size, bold=bold)
        x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
        self.rect(x0 - 8, y - size * 0.95, w + 16, size * 1.3, fill=bg, rx=6)
        self.text(x, y, s, size, color, bold, anchor)

    def card(self, x, y, w, h, title, lines=(), color=None, ts=31, ls=24, fill="white", hl=False,
             tag=None, gap=1.42, title_color=None, mono=False, bar=True):
        """흰 카드 + 왼쪽 색 막대(setup 그림과 같은 형식). lines 항목은 str 또는 (str, dict)."""
        color = color or self.color
        if hl:
            self.rect(x, y, w, h, fill=self.tint, stroke=color, sw=3)
        else:
            self.rect(x, y, w, h, fill=fill)
        tx = x + 50 if bar else x + 28
        if bar:
            self.rect(x + 22, y + 22, 10, h - 44, fill=color, rx=5)
        maxw = x + w - 24 - tx
        ty = y + 22 + ts * 0.98
        if title:
            tmax = maxw
            if tag:
                tagw = tw(tag, 20, bold=True) + 28
                self.pill(x + w - 20 - tagw, y + 18, tag, 20, color, "white", stroke=color, pad=14, h=34)
                tmax = maxw - tagw - 12
            self.text(tx, ty, title, ts, title_color or color, True, maxw=tmax, where="(card title)")
            cy = ty + ls * 0.55 + ls * 1.05
        else:
            cy = y + 22 + ls
        for ln in lines:
            opt = {}
            if isinstance(ln, tuple):
                ln, opt = ln
            if ln:
                self.text(tx + opt.get("indent", 0), cy, ln, opt.get("size", ls), opt.get("color", NAVY),
                          opt.get("bold", False), mono=opt.get("mono", mono), maxw=maxw - opt.get("indent", 0),
                          where="(card line)")
            cy += opt.get("size", ls) * gap
        last = cy - ls * gap
        if last + ls * 0.3 > y + h - 8:
            WARNINGS.append(f"{self.name}: 카드 '{title}' 세로 넘침 ({last:.0f} > {y + h - 8:.0f})")

    # ---------------- 머리·꼬리
    def _header(self, num, title, subtitle):
        c = self.color
        self.rect(84, 68, 12, 119, fill=c, rx=5)
        kicker = "SAFETYMATE / SS01 / " + ("전체 구조" if self.stage == "O" else
                                              ("심화 · 선택" if self.stage == "A" else f"STAGE {self.stage}")) + f" · {num}"
        self.text(128, 100, kicker, 27, c, True)
        self.text(125, 181, title, 54, NAVY, True, maxw=1700)
        self.text(88, 254, subtitle, 31, NAVY, maxw=1740)
        # 단계 표시 띠: 현재 단계만 채운다
        x = W - 85
        items = list(STAGES.items())[::-1]
        for key, (col, tint, lab) in items:
            cur = key == self.stage or self.stage == "O" and key != "A"
            w = tw(lab, 21, bold=True) + 30
            x -= w
            if cur:
                self.rect(x, 64, w, 40, fill=col, rx=20)
                self.text(x + w / 2, 91, lab, 21, "white", True, "middle")
            else:
                self.rect(x, 64, w, 40, fill="white", stroke=LINE, sw=2, rx=20)
                self.text(x + w / 2, 91, lab, 21, FAINT, True, "middle")
            x -= 10

    def _check(self, msg):
        self.rect(82, 914, 1756, 105, fill=NAVY)
        self.text(128, 981, "CHECK", 30, "#6CE0CC", True)
        self.text(290, 982, msg, 31, "white", True, maxw=1520)

    def svg(self) -> str:
        defs = "".join(f'<marker id="{m}" markerWidth="5" markerHeight="5" refX="4.5" refY="2.5" orient="auto">'
                       f'<path d="M0 0L5 2.5L0 5Z" fill="{c}"/></marker>' for c, m in self.markers.items())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
                f'font-family="{FONT}"><defs>{defs}</defs><rect x="0" y="0" width="{W}" height="{H}" fill="{BG}"/>'
                + "".join(self.el) + "</svg>\n")


# ================================================================== 그림들
def overview_01():
    f = Fig("ss01_overview_01_cumulative_architecture", "O", "01", "SafetyMate는 네 층을 차례로 쌓아 만든다",
            "아래 층이 위 층의 재료가 된다. 각 교시는 이전 교시 코드를 지우지 않고 그 위에 더한다.",
            "지금 몇 교시인지, 그 층이 아래 층의 무엇을 그대로 쓰는지 먼저 짚고 시작한다.")
    rows = [  # 위에서 아래로: STAGE 4 → 1
        ("4", "STAGE 4", "제품화·비교", [("FastAPI /api", "main.py · api.py"), ("SSE 진행 상황", "/runs/{id}/stream"),
                                       ("React 대시보드", "승인함 · 보고서"), ("LangSmith · 비교", "compare.ps1")]),
        ("3", "STAGE 3", "개인 에이전트", [("이벤트 + pre_gate", "LLM 0회 사전 판단"), ("프로필 · 이전 상태", "get_case_context"),
                                       ("세 가지 판단", "finalize 서버 확정"), ("HITL 승인 → 재개", "Mock Outbox")]),
        ("2", "STAGE 2", "Deep Agent", [("create_deep_agent", "basic · safetymate"), ("write_todos 계획", "TodoListMiddleware"),
                                       ("task → Subagent", "research · safety"), ("가상 파일시스템", "/research.md 등")]),
        ("1", "STAGE 1", "지식·검색", [("PDF 로딩·청킹", "loader · chunker"), ("Embedding", "벡터 1536차원"),
                                    ("pgvector 저장", "PostgreSQL chunks"), ("근거 검색", "ss01_retrieval")]),
    ]
    y0, bh, gap = 300, 136, 14
    for i, (k, st, name, chips) in enumerate(rows):
        col, tint, _ = STAGES[k]
        y = y0 + i * (bh + gap)
        f.rect(85, y, 1385, bh, fill="white")
        f.rect(85, y, 250, bh, fill=col, rx=22)
        f.rect(300, y, 35, bh, fill=col, rx=0)
        f.text(110, y + 56, st, 28, "white", True)
        f.text(110, y + 100, name, 27, "white", True, maxw=215)
        cw, cg, cx = 266, 14, 352
        for j, (t, s) in enumerate(chips):
            x = cx + j * (cw + cg)
            f.rect(x, y + 16, cw, bh - 32, fill=tint, rx=16)
            f.text(x + 18, y + 60, t, 24, col, True, maxw=cw - 30)
            f.text(x + 18, y + 98, s, 22, NAVY, maxw=cw - 30)
    # 쌓임 화살표(왼쪽 바깥은 공간이 없으므로 띠 사이 오른쪽 위 방향 표시)
    # 심화(선택) 열
    col, tint, _ = STAGES["A"]
    f.rect(1500, 300, 335, 586, fill="white", stroke=col, sw=3, dash="12 8")
    f.text(1525, 348, "심화 · 선택", 28, col, True)
    f.text(1525, 382, "기본 Kit 실습 밖", 22, TEXT2)
    adv = [("해커톤 경로 B", ["LangChain 로더·분할기", "LangGraph 그래프"]),
           ("역할별 모델", ["SS01_*_MODEL", "역할마다 다른 모델"]),
           ("상시 수집", ["collect-notices.ps1", "Phase 2 개념"])]
    for i, (t, ls) in enumerate(adv):
        y = 410 + i * 158
        f.rect(1520, y, 295, 140, fill=tint, rx=16)
        f.text(1540, y + 42, t, 25, col, True, maxw=260)
        for j, l in enumerate(ls):
            f.text(1540, y + 80 + j * 32, l, 21, NAVY, maxw=262)
    return f


def stage02_01():
    f = Fig("ss01_stage02_01_rag_vs_deep_agent", "2", "01", "RAG 파이프라인과 Deep Agent의 차이",
            "같은 검색 도구를 쓰지만, 순서를 코드가 정하느냐 모델이 정하느냐가 다르다.",
            "ask.ps1 출력의 '== 도구 호출(순서)'에서 모델이 고른 순서를 확인한다.")
    c1 = STAGES["1"][0]
    # 왼쪽: 1교시 RAG
    f.rect(85, 300, 800, 590, fill="white")
    f.text(115, 350, "1교시 RAG · 순서가 코드에 고정", 30, c1, True)
    steps = [("질문", "비계 작업발판 추락을 막으려면?"), ("검색 1회", "pgvector에서 상위 k개 청크"),
             ("LLM 1회", "검색 결과를 붙여 답변 생성"), ("답변", "근거 [[chunk_id]] 인용")]
    for i, (t, s) in enumerate(steps):
        y = 385 + i * 125
        f.rect(140, y, 690, 92, fill=STAGES["1"][1], rx=16)
        f.text(170, y + 58, t, 28, c1, True)
        f.text(360, y + 58, s, 24, NAVY, maxw=450)
        if i < 3:
            f.arrow([(485, y + 94), (485, y + 120)], c1, sw=4)
    # 오른쪽: Deep Agent
    c = f.color
    f.rect(935, 300, 900, 590, fill=f.tint, stroke=c, sw=3)
    f.text(965, 350, "2교시 Deep Agent · 모델이 다음 행동을 고름", 30, c, True)
    f.rect(1000, 385, 770, 80, fill="white", rx=16)
    f.text(1030, 437, "질문 → create_deep_agent(name=\"basic_rag_agent\")", 25, NAVY, True, maxw=720)
    f.arrow([(1385, 467), (1385, 505)], c, sw=4)
    # 루프
    f.card(990, 512, 330, 200, "LLM", ["무엇을 할지 판단", "도구 호출 또는 답변"], c, ts=30, ls=23)
    f.card(1450, 512, 330, 200, "Tools", [("write_todos", {"mono": True}), ("search_documents", {"mono": True}),
                                          "(1~2회 검색)"], c, ts=30, ls=23)
    f.arrow([(1322, 570), (1440, 570)], c, sw=4)
    f.label(1381, 556, "tool_call", c, 21, "middle", bg=f.tint)
    f.arrow([(1448, 660), (1330, 660)], c, sw=4)
    f.label(1389, 646, "결과", c, 21, "middle", bg=f.tint)
    f.text(1385, 745, "↻ 필요한 만큼 반복 (계획 → 검색 → 정리)", 24, c, True, "middle")
    f.arrow([(1155, 714), (1155, 780)], c, sw=4)
    f.rect(1000, 788, 770, 80, fill="white", rx=16)
    f.text(1030, 840, "답변 + [[chunk_id]] · 상태에 messages · todos 남음", 25, NAVY, True, maxw=720)
    return f


def stage02_02():
    f = Fig("ss01_stage02_02_coordinator_subagent", "2", "02", "Coordinator가 일을 나눠 맡긴다",
            "Coordinator는 task 도구로 Subagent 2개에 차례로 위임하고, 결과는 같은 작업공간 파일로 주고받는다.",
            "Trace에서 task(research-analyst)가 task(safety-analyst)보다 먼저 끝나는지 본다.")
    c = f.color
    f.card(300, 300, 1320, 165, "Coordinator  ·  create_deep_agent(name=\"safetymate\")",
           [("직접 쓰는 도구: get_case_context · write_todos · task · write_file", {}),
            ("submit_decision · send_review_request(승인 필요)", {})], c, hl=True, ts=31, ls=25, tag="TODO 2-4")
    # 위임 화살표
    f.arrow([(470, 467), (470, 560)], c)
    f.label(492, 522, "① task: research-analyst", c, 23)
    f.arrow([(380, 558), (380, 475)], MUTED, sw=4, dash="10 8")
    f.label(362, 522, "EVIDENCE: id…", MUTED, 21, "end")
    f.arrow([(1450, 467), (1450, 560)], c)
    f.label(1428, 522, "② 결과를 받은 뒤 task: safety-analyst", c, 23, "end")
    f.arrow([(1545, 558), (1545, 475)], MUTED, sw=4, dash="10 8")
    f.label(1563, 522, "RECOMMENDATION", MUTED, 21)
    f.card(85, 568, 690, 205, "research-analyst", [
        ("도구: search_safety_documents (최대 3회)", {}),
        ("쓰기: /research.md · /evidence.json", {}),
        ("끝 줄: EVIDENCE: id1,id2,…", {"color": TEXT2})], c, ts=30, ls=24, tag="TODO 3-3")
    f.card(1145, 568, 690, 205, "safety-analyst", [
        ("도구: get_existing_assessment", {}),
        ("읽기: /research.md → 쓰기: /analysis.md", {}),
        ("끝 줄: RECOMMENDATION: ACTION|SILENT|HOLD", {"color": TEXT2, "size": 22})], c, ts=30, ls=24, tag="TODO 3-3")
    f.arrow([(780, 680), (1135, 680)], MUTED, sw=4, dash="10 8")
    f.label(958, 664, "파일로 전달", MUTED, 22, "middle")
    f.rect(85, 795, 1750, 95, fill="white", stroke=LINE, sw=2)
    f.text(115, 835, "공유 작업공간  FilesystemBackend(root=workspace/<user_id>/<run_id>, virtual_mode=True)", 24, NAVY,
           True, maxw=1700)
    f.text(115, 872, "꺼 둔 것: general-purpose Subagent · execute · glob · grep · delete (HarnessProfile + GuardMiddleware)",
           22, TEXT2, maxw=1700)
    return f


def stage02_03():
    f = Fig("ss01_stage02_03_planning_todo", "2", "03", "write_todos: 모델이 직접 쓰고 고치는 계획",
            "TodoListMiddleware가 write_todos 도구와 todos 상태를 붙인다. 모델은 일을 진행하며 상태를 바꾼다.",
            "ask.ps1 출력의 '== 계획(todos)'과 Trace의 write_todos run 수를 확인한다.")
    c = f.color
    st = {"pending": ("#7A8B99", "#EEF2F5"), "in_progress": ("#B4530F", "#FBEBDD"), "completed": (OK, "#E5F3E6")}
    items = ["관련 근거 검색", "근거 정리", "답변 작성 [[chunk_id]]"]
    snaps = [("① 계획 세우기", ["pending", "pending", "pending"]),
             ("② 검색하는 중", ["completed", "in_progress", "pending"]),
             ("③ 모두 끝남", ["completed", "completed", "completed"])]
    for i, (t, ss) in enumerate(snaps):
        x = 85 + i * 605
        f.rect(x, 300, 540, 345, fill="white", stroke=c if i == 1 else None, sw=3)
        f.text(x + 28, 348, t, 29, c, True)
        f.text(x + 512, 348, "write_todos", 22, TEXT2, anchor="end", mono=True)
        for j, s in enumerate(ss):
            y = 378 + j * 86
            fg, bg = st[s]
            f.rect(x + 24, y, 492, 70, fill=bg, rx=14)
            f.pill(x + 40, y + 17, s, 19, "white", fg, h=36, pad=12, mono=True)
            f.text(x + 212, y + 45, items[j], 24, NAVY, maxw=290)
        if i < 2:
            f.arrow([(x + 548, 472), (x + 597, 472)], c)
    f.text(85, 695, "코드에서 계획이 지나가는 길", 26, NAVY, True)
    chain = [("TodoListMiddleware()", ["build_basic_agent", "middleware=[…]"]),
             ("write_todos 호출", ["모델이 todos 목록 작성", "상태를 바꿀 때 다시 호출"]),
             ("state[\"todos\"]", ["결과 상태에 남음", "messages와 함께 반환"]),
             ("plan_updated", ["SSE 이벤트 (STAGE 4)", "React PlanView 탭"])]
    for i, (t, ls) in enumerate(chain):
        x = 85 + i * 450
        f.card(x, 718, 400, 172, t, ls, c, ts=27, ls=23, mono=False, hl=(i == 1))
        if i < 3:
            f.arrow([(x + 404, 804), (x + 442, 804)], c, sw=4)
    return f


def stage02_04():
    f = Fig("ss01_stage02_04_tool_calling", "2", "04", "Tool calling: 함수 설명이 곧 모델의 선택지",
            "@tool 함수의 이름·docstring·인자 타입이 스키마가 되고, 모델은 이름과 인자만 골라 요청한다.",
            "Trace에서 search_documents Tool run의 입력(query, k)과 출력 JSON의 chunk_id를 본다.")
    c = f.color
    cw, ch = 540, 258
    xs = [85, 690, 1295]
    top = [("① 도구 정의 · TODO 2-1", [("@tool", {"mono": True}), ("def search_documents(", {"mono": True}),
                                     ("    query: str, k: int = 4", {"mono": True}), (") -> str:", {"mono": True}),
                                     ("    \"\"\"…근거 검색…\"\"\"", {"mono": True})]),
           ("② 모델이 받는 스키마", [("name: search_documents", {"mono": True}), ("description: docstring", {"mono": True}),
                                  ("args: query(str), k(int)", {"mono": True}), ("모델은 이 설명만 보고 고른다", {})]),
           ("③ 모델의 tool_call", [("AIMessage.tool_calls", {"mono": True}), ("name=\"search_documents\"", {"mono": True}),
                                 ("args={\"query\": \"비계 추락\",", {"mono": True}), ("      \"k\": 4}", {"mono": True})])]
    for x, (t, ls) in zip(xs, top):
        f.card(x, 300, cw, ch, t, ls, c, ts=27, ls=23, gap=1.36, hl=(x == 85))
    f.arrow([(xs[0] + cw + 4, 430), (xs[1] - 10, 430)], c)
    f.arrow([(xs[1] + cw + 4, 430), (xs[2] - 10, 430)], c)
    f.arrow([(xs[2] + cw / 2, 562), (xs[2] + cw / 2, 622)], c)
    bot = [("⑥ 최종 답변", ["모델이 ToolMessage를 읽고", "검색 결과만으로 3~5문장",
                          ("… 안전난간 복구 [[D01-p027-c00]]", {"size": 21})]),
           ("⑤ ToolMessage (문자열 JSON)", [("{\"results\": [", {"mono": True}),
                                          ("  {\"chunk_id\": \"D01-p027-c00\",", {"mono": True, "size": 21}),
                                          ("   \"text\": \"…\", …}]}", {"mono": True})]),
           ("④ 도구 실행", [("retriever.search(query, k)", {"mono": True}), "k는 1~8로 제한",
                          "Live: pgvector / 오프라인: 키워드"])]
    for x, (t, ls) in zip(xs, bot):
        f.card(x, 630, cw, ch, t, ls, c, ts=27, ls=23, gap=1.36)
    f.arrow([(xs[2] - 4, 760), (xs[1] + cw + 10, 760)], c)
    f.arrow([(xs[1] - 4, 760), (xs[0] + cw + 10, 760)], c)
    return f


def stage02_05():
    f = Fig("ss01_stage02_05_virtual_filesystem", "2", "05", "가상 파일시스템: 중간 결과를 파일로 남긴다",
            "Agent는 '/research.md' 같은 가상 경로만 보고, 실제로는 사용자·실행별 폴더 안에만 쓴다.",
            "화면 files 탭 또는 /api/runs/{id}/files에서 네 파일이 어느 단계에서 생겼는지 본다.")
    c = f.color
    agents = [("research-analyst", ["write_file", "/research.md · /evidence.json"]),
              ("safety-analyst", ["read_file → write_file", "/analysis.md"]),
              ("Coordinator", ["ACTION일 때만 write_file", "/safety_report.md"])]
    for i, (t, ls) in enumerate(agents):
        y = 300 + i * 200
        f.card(85, y, 520, 175, t, ls, c, ts=28, ls=23)
        f.arrow([(609, y + 88), (668, y + 88)], c)
    # 가운데 폴더
    f.rect(678, 300, 560, 590, fill=f.tint, stroke=c, sw=3)
    f.text(706, 345, "FilesystemBackend", 29, c, True)
    f.text(706, 380, "virtual_mode=True", 23, NAVY, mono=True)
    tree = ["workspace/", " └ u-construction/", "    └ <run_id>/", "       ├ research.md", "       ├ evidence.json",
            "       ├ analysis.md", "       └ safety_report.md"]
    for i, t in enumerate(tree):
        f.text(706, 432 + i * 36, t, 24, NAVY, mono=True, bold=i >= 3)
    f.rect(700, 705, 516, 165, fill="white", rx=14)
    rules = ["'..'·절대 경로 → 폴더 밖 차단", "숨김 파일 쓰기 금지 (PERMISSIONS)", "사용자 · 실행마다 다른 폴더",
             "Subagent끼리 같은 폴더 공유"]
    for i, r in enumerate(rules):
        f.text(722, 742 + i * 36, "· " + r, 22, NAVY, maxw=480)
    # 오른쪽 서버
    f.arrow([(1242, 460), (1300, 460)], c)
    f.card(1310, 300, 525, 300, "서버가 보고서 조립", ["reports.py", "1~8절: Agent 본문", "9. 출처: 검색된 chunk 원문",
                                                   "10. 검토 및 승인 상태", ("출처는 서버가 DB에서 붙임", {"color": TEXT2})],
           c, ts=28, ls=23)
    f.arrow([(1242, 745), (1300, 745)], c)
    f.card(1310, 640, 525, 250, "API와 화면", [("/api/runs/{id}/files", {"mono": True, "size": 22}), "→ FilesView 탭",
                                             ("/api/runs/{id}/report", {"mono": True, "size": 22}), "→ ReportView 탭"],
           c, ts=28, ls=23)
    return f


def stage03_01():
    f = Fig("ss01_stage03_01_event_decision_flow", "3", "01", "이벤트가 도착하면 누가 판단하는가",
            "서버 규칙으로 끝낼 수 있는 경우는 LLM 없이 끝내고, 나머지만 Deep Agent가 판단한 뒤 서버가 확정한다.",
            "replay-event.ps1 표: 결과 열 EXISTING_*는 멱등, 사유 코드 DUPLICATE_EVENT 등은 사전 판단.")
    c = f.color
    xs, cw = [85, 541, 997, 1453], 382
    row1 = [("이벤트 도착", ["POST /api/events", "replay-event.ps1"], False, None),
            ("register()", ["content_hash", "material_hash"], False, None),
            ("pre_gate()", ["LLM 호출 0회", "사용자별 이전 상태 비교"], True, "TODO 3-1"),
            ("Deep Agent 실행", ["path = agent", "QUEUED → RUNNING"], False, None)]
    for x, (t, ls, hl, tag) in zip(xs, row1):
        f.card(x, 300, cw, 165, t, ls, c, ts=28, ls=23, hl=hl, tag=tag)
    for i in range(3):
        f.arrow([(xs[i] + cw + 4, 382), (xs[i + 1] - 10, 382)], c)
    # pre_gate 분기
    f.arrow([(1040, 467), (1040, 505), (330, 505), (330, 552)], MUTED, sw=4)
    f.label(560, 495, "같은 (event_id, version)", MUTED, 21)
    f.arrow([(1250, 467), (1250, 552)], c, sw=4)
    f.card(85, 560, 520, 170, "existing · 멱등", ["새 실행을 만들지 않음", "이전 결과를 그대로 보여 줌"], MUTED, ts=27, ls=23)
    f.card(660, 560, 720, 330, "deterministic · SILENT", [
        ("DUPLICATE_EVENT", {"mono": True, "bold": True}), ("  다른 ID로 같은 본문 재게시", {"size": 21}),
        ("NON_MATERIAL_CHANGE", {"mono": True, "bold": True}), ("  판단 필드 변화 없음(표기 수정)", {"size": 21}),
        ("STALE_VERSION · ALREADY_RESOLVED", {"mono": True, "bold": True}),
        ("  옛 버전 늦게 도착 · 이미 해결됨", {"size": 21})], DEC["SILENT"], ts=27, ls=23, gap=1.3)
    # agent 열
    f.arrow([(1644, 467), (1644, 552)], c, sw=4)
    f.card(1453, 560, cw, 145, "submit_decision", ["LLM이 판단을 제안", "보고서 초안 · 근거 ID"], c, ts=27, ls=22)
    f.arrow([(1644, 707), (1644, 740)], c, sw=4)
    f.card(1453, 745, cw, 145, "finalize()", ["서버가 규칙으로 확정", "ACTION·SILENT·HOLD"], c, ts=27, ls=22, hl=True,
           tag="TODO 3-4")
    f.rect(85, 755, 520, 135, fill="white")
    f.text(110, 795, "결과 상태 (runs.status)", 24, NAVY, True)
    f.text(110, 835, "ACTION → WAITING_APPROVAL", 22, DEC["ACTION"], True, mono=True)
    f.text(110, 870, "SILENT · HOLD → COMPLETED", 22, DEC["SILENT"], True, mono=True)
    return f


def stage03_02():
    f = Fig("ss01_stage03_02_personalization_state", "3", "02", "개인화: 누구에게, 몇 번째로 온 이벤트인가",
            "같은 이벤트라도 담당자의 업종·설비와 이전 처리 기록에 따라 판단이 달라진다.",
            "get_case_context Tool run 출력에 user_profile과 previous_state가 함께 들어 있는지 본다.")
    c = f.color
    srcs = [("get_event_details", "events · 이 사용자가 본 이전 버전", False, None),
            ("get_user_profile", "user_profiles · 업종·설비·관심 위험", True, "TODO 3-2"),
            ("get_previous_state", "user_event_state · runs · approvals", False, None)]
    for i, (t, s, hl, tag) in enumerate(srcs):
        y = 298 + i * 98
        f.rect(85, y, 620, 86, fill=f.tint if hl else "white", stroke=c if hl else None, sw=3, rx=16)
        f.text(110, y + 37, t, 25, c, True, mono=True)
        f.text(110, y + 71, s, 21, NAVY, maxw=580)
        if tag:
            f.pill(690, y + 10, tag, 18, c, "white", stroke=c, pad=10, h=30, anchor="end")
        f.arrow([(707, y + 43), (745, y + 43)], c, sw=4, head=False)
    f.arrow([(745, 341), (745, 537)], c, sw=4, head=False)
    f.arrow([(745, 440), (790, 440)], c, sw=4)
    f.card(800, 355, 430, 170, "get_case_context()", ["세 조회를 한 번에", "작업 시작 때 1회 호출"], c, ts=28, ls=23)
    f.arrow([(1234, 440), (1285, 440)], c)
    f.card(1295, 330, 540, 220, "Coordinator 판단", ["담당자 업종·설비와 대조", "이전 판단·승인 결과 반영",
                                                   "user_id는 Tool 인자로 받지 않음"], c, ts=28, ls=23)
    f.text(85, 632, "u-construction(건설현장 안전관리자)에게 도착한 순서  ·  data/events/replay_order.json", 25, NAVY, True,
           maxw=1750)
    steps = [("E01 · EVT-SCF-001 v1", "agent", "ACTION 기대", "승인 요청 생성", DEC["ACTION"]),
             ("E03 · 다른 ID 재게시", "pre_gate", "SILENT", "DUPLICATE_EVENT", DEC["SILENT"]),
             ("E08 · v2 실질 정정", "agent", "ACTION 기대", "v1 요청 SUPERSEDED", DEC["ACTION"]),
             ("E09 · v3 표기 수정", "pre_gate", "SILENT", "NON_MATERIAL_CHANGE", DEC["SILENT"])]
    for i, (t, path, d, why, col) in enumerate(steps):
        x = 85 + i * 450
        f.rect(x, 660, 400, 230, fill="white")
        f.text(x + 24, 705, t, 24, NAVY, True, maxw=360)
        f.pill(x + 24, 724, "path: " + path, 19, c, f.tint, pad=12, h=34)
        f.text(x + 24, 810, d, 28, col, True)
        f.text(x + 24, 852, why, 22, TEXT2, mono=True, maxw=360)
        if i < 3:
            f.arrow([(x + 404, 775), (x + 442, 775)], c, sw=4)
    return f


def stage03_03():
    f = Fig("ss01_stage03_03_action_silent_hold", "3", "03", "판단은 세 가지: ACTION · SILENT · HOLD",
            "판단마다 쓸 수 있는 reason_code가 정해져 있고, 다음에 일어나는 일도 다르다.",
            "LLM이 ACTION을 내도 서버 규칙에 걸리면 HOLD로 바뀐다. runs.decision과 reason_code로 확인한다.")
    cols = [("ACTION", "담당자 검토·조치가 필요", ["RELEVANT_NEW_RISK", "ASSESSMENT_GAP", "MATERIAL_CORRECTION"],
             ["/safety_report.md 작성", "send_review_request", "→ WAITING_APPROVAL"]),
            ("SILENT", "알릴 필요 없음", ["NOT_RELEVANT", "ALREADY_COVERED", "DUPLICATE_EVENT ¹", "NON_MATERIAL_CHANGE ¹",
                                      "STALE_VERSION ¹", "ALREADY_RESOLVED ¹"], ["보고서·알림 없음 → COMPLETED"]),
            ("HOLD", "근거·정보 부족으로 보류", ["INSUFFICIENT_EVIDENCE", "INSUFFICIENT_INFORMATION", "CONFLICTING_EVIDENCE",
                                         "NO_EVIDENCE"], ["발송 없음 · 확인 사항 기록", "→ COMPLETED"])]
    for i, (d, mean, codes, nxt) in enumerate(cols):
        x, col = 85 + i * 600, DEC[d]
        f.rect(x, 300, 550, 430, fill="white")
        f.rect(x, 300, 550, 66, fill=col, rx=22)
        f.rect(x, 340, 550, 26, fill=col, rx=0)
        f.text(x + 28, 348, d, 34, "white", True, mono=True)
        f.text(x + 28, 408, mean, 27, col, True, maxw=500)
        f.text(x + 28, 446, "reason_code", 20, FAINT, True, mono=True)
        for j, cd in enumerate(codes):
            f.text(x + 28, 480 + j * 32, cd, 22, NAVY, mono=True, maxw=500)
        y = 480 + len(codes) * 32 + 26 if len(codes) < 6 else 690
        if len(codes) < 6:
            f.rect(x + 24, y - 6, 502, 1.5, fill=LINE, rx=0)
            for j, n in enumerate(nxt):
                f.text(x + 28, y + 30 + j * 34, n, 23, col if n.startswith("→") else NAVY, n.startswith("→"), maxw=500)
        else:
            f.text(x + 28, 712, nxt[0], 23, NAVY, maxw=500)
    f.text(1835, 756, "¹ pre_gate가 LLM 없이 정하는 SILENT", 20, TEXT2, anchor="end")
    # 서버 강등 규칙
    c = f.color
    f.rect(85, 770, 1750, 120, fill=f.tint, stroke=c, sw=3)
    f.text(110, 810, "서버 확정 규칙  apply_action_rules · TODO 3-4", 23, c, True)
    f.text(110, 846, "ACTION을 HOLD로 바꾸는 경우", 21, NAVY)
    rules = [("근거 없음", "NO_EVIDENCE"), ("검색 안 된 인용", "CITATION_INVALID"), ("보고서 없음", "AGENT_INCOMPLETE"),
             ("법령 미확인", "LAW_REFERENCE_UNVERIFIED")]
    x = 640
    for a, b in rules:
        w = max(tw(a, 21, bold=True), tw(b, 19, mono=True)) + 30
        f.rect(x, 784, w, 92, fill="white", rx=14)
        f.text(x + 15, 818, a, 21, NAVY, True)
        f.text(x + 15, 854, b, 19, DEC["HOLD"], True, mono=True)
        x += w + 14
    if x > 1830:
        WARNINGS.append(f"{f.name}: 규칙 칩 넘침 {x}")
    return f


def stage03_04():
    f = Fig("ss01_stage03_04_hitl_approve_resume", "3", "04", "사람이 승인해야 밖으로 나간다 (HITL)",
            "send_review_request에서 멈춘 같은 실행(thread_id = run_id)을 사람의 결정으로 이어서 실행한다.",
            "승인 전 outbox가 비어 있고, 승인 후에만 Mock Outbox에 1건 생기는지 확인한다.")
    c = f.color
    xs, cw = [85, 535, 985, 1435], 400
    row1 = [("① send_review_request", ["ACTION 직후 Coordinator가", "호출 → 바로 실행 안 됨"], False),
            ("② interrupt + 저장", ["interrupt_on: approve|reject", "PostgresSaver 체크포인트", "(ss01_checkpoints)"], True),
            ("③ 승인 대기", [("runs: WAITING_APPROVAL", {"mono": True, "size": 20}),
                          ("approvals: PENDING_APPROVAL", {"mono": True, "size": 20}), "SSE: approval_required"], False),
            ("④ 사람이 결정", ["React 승인함 · 승인 PIN", ("POST …/approve | …/reject", {"size": 21}),
                           ("→ APPROVED | REJECTED", {"mono": True, "size": 20})], True)]
    for x, (t, ls, hl) in zip(xs, row1):
        f.card(x, 300, cw, 205, t, ls, c, ts=26, ls=22, hl=hl)
    for i in range(3):
        f.arrow([(xs[i] + cw + 4, 402), (xs[i + 1] - 10, 402)], c)
    f.arrow([(1635, 507), (1635, 552)], c)
    row2 = [(85, 520, "⑦ 실행 종료", [("runs: COMPLETED", {"mono": True, "size": 21}), "SSE: approval_result",
                                    "· run_completed"]),
            (655, 600, "⑥ 결과", [("approve → Mock Outbox 기록 → EXECUTED", {"size": 22}),
                                 ("reject → 발송 차단 (REJECTED)", {"size": 22}),
                                 ("실제 이메일·Slack은 호출하지 않음", {"size": 22, "color": TEXT2})]),
            (1305, 530, "⑤ 같은 run 재개", [("Command(resume={", {"mono": True, "size": 21}),
                                         ("  \"decisions\": [{\"type\": …}]})", {"mono": True, "size": 21}),
                                         ("run_name: safetymate_resume", {"size": 21})])]
    for x, w, t, ls in row2:
        f.card(x, 560, w, 200, t, ls, c, ts=26, ls=22, hl=(t.startswith("⑤")))
    f.arrow([(1301, 660), (1265, 660)], c)
    f.arrow([(651, 660), (615, 660)], c)
    # 예외
    f.rect(85, 785, 1750, 105, fill="white", stroke=DEC["HOLD"], sw=2, dash="10 7")
    f.text(110, 822, "대기 중 예외 · 서버가 결정(자동 승인 없음)", 23, DEC["HOLD"], True)
    f.text(110, 862, "EXPIRED", 22, NAVY, True, mono=True)
    f.text(225, 862, "유효시간(기본 1440분) 경과 → 발송 없이 종료", 22, NAVY)
    f.text(850, 862, "SUPERSEDED", 22, NAVY, True, mono=True)
    f.text(1003, 862, "같은 event_id 실질 정정 도착 → 기존 요청 무효 · 새 버전 재분석", 22, NAVY, maxw=820)
    return f


def stage04_01():
    f = Fig("ss01_stage04_01_fastapi_react", "4", "01", "FastAPI와 React로 묶은 SafetyMate",
            "React는 /api로 요청하고, FastAPI는 실행을 백그라운드로 넘긴 뒤 진행 상황을 DB에서 읽어 SSE로 보낸다.",
            "start-backend.ps1(:8001)과 start-frontend.ps1(:5173)을 띄우고 /api/health를 연다.")
    c = f.color
    f.card(85, 300, 560, 590, "React  ·  Vite :5173", [
        ("EventInbox", {"bold": True}), ("  이벤트 고르기 · 제출", {"color": TEXT2}),
        ("RunList", {"bold": True}), ("  실행 목록", {"color": TEXT2}),
        ("RunDetailView 탭", {"bold": True}), ("  timeline · plan · subagents", {"mono": True, "size": 21}),
        ("  evidence · files · report", {"mono": True, "size": 21}), ("  approval", {"mono": True, "size": 21}),
        ("ApprovalsView", {"bold": True}), ("  승인함 (승인 PIN)", {"color": TEXT2}), ("", {}),
        ("api.ts · useRunStream.ts", {"color": TEXT2})], STAGES["1"][0], ts=29, ls=23, gap=1.3)
    f.card(745, 300, 560, 590, "FastAPI · :8001", [
        ("POST /api/events", {"mono": True}), ("GET  /api/runs/{id}", {"mono": True}),
        ("GET  /api/runs/{id}/stream", {"mono": True, "bold": True}), ("GET  /api/runs/{id}/report", {"mono": True}),
        ("POST /api/approvals/{id}/approve", {"mono": True}), ("POST /api/approvals/{id}/reject", {"mono": True}),
        ("GET  /api/outbox", {"mono": True}), ("", {}), ("main.py · api.py", {"color": TEXT2}),
        ("Vite 프록시: /api → :8001 (SSE 포함)", {"color": TEXT2}), ("Agent 실행은 기다리지 않고 202 응답", {"color": TEXT2})], c, ts=29, ls=22,
        gap=1.42, hl=True, tag="TODO 4-2")
    f.arrow([(649, 420), (735, 420)], c)
    f.label(692, 406, "HTTP", c, 21, "middle")
    f.arrow([(741, 560), (655, 560)], c, dash="12 8")
    f.label(698, 546, "SSE", c, 21, "middle")
    f.card(1405, 300, 430, 270, "runs.py", ["submit_event → pre_gate", "스레드풀에서 _execute", "build_agent → Deep Agent",
                                           "emit() → run_events"], MUTED, ts=29, ls=22)
    f.card(1405, 640, 430, 250, "PostgreSQL", [("ss01_safetymate", {"mono": True, "bold": True}),
                                               ("runs · run_events", {"size": 21}), ("approvals · outbox", {"size": 21}),
                                               ("ss01_checkpoints", {"mono": True, "bold": True})], STAGES["1"][0], ts=29,
           ls=22, gap=1.36)
    f.arrow([(1309, 420), (1395, 420)], MUTED)
    f.arrow([(1620, 574), (1620, 630)], MUTED)
    f.arrow([(1395, 765), (1309, 765)], MUTED)
    f.label(1352, 751, "읽기", MUTED, 21, "middle")
    return f


def stage04_02():
    f = Fig("ss01_stage04_02_sse_progress", "4", "02", "SSE: 실행 중 진행 상황을 실시간으로",
            "진행 이벤트는 먼저 run_events 테이블에 순번(seq)과 함께 저장되고, SSE는 그 표를 순서대로 흘려보낸다.",
            "브라우저를 새로 고쳐도 같은 seq부터 이어지는지 timeline 탭에서 확인한다.")
    c = f.color
    chain = [("emit(type, payload)", ["GuardMiddleware · runs.py", "도구·Subagent·판단 때"]),
             ("run_events 테이블", ["seq · type · payload", "재시작해도 남음"]),
             ("SSE 엔드포인트", [("/api/runs/{id}/stream", {"mono": True, "size": 20}), "0.5초마다 새 seq 조회"]),
             ("useRunStream", ["EventSource 구독", "화면 탭 갱신"])]
    for i, (t, ls) in enumerate(chain):
        x = 85 + i * 450
        f.card(x, 295, 400, 160, t, ls, c, ts=26, ls=22, hl=(i == 2), tag="TODO 4-2" if i == 2 else None)
        if i < 3:
            f.arrow([(x + 404, 375), (x + 442, 375)], c, sw=4)
    f.text(85, 505, "실제 이벤트 이름 · ACTION 실행 한 번의 흐름 예", 24, NAVY, True)
    rows = [["run_queued", "run_started", "plan_updated", "subagent_started", "tool_started", "evidence_retrieved"],
            ["tool_completed", "file_created", "subagent_completed", "decision_made", "report_saved",
             "approval_required"],
            ["approval_decided", "run_resumed", "approval_result", "run_completed"]]
    ends = {1: "stream_paused", 2: "stream_end"}
    for r, names in enumerate(rows):
        y = 525 + r * 72
        x = 85
        if r == 2:
            x += f.pill(x, y, "승인 후", 21, "white", STAGES["3"][0], pad=14, h=48) + 30
        for i, n in enumerate(names):
            w = f.pill(x, y, n, 21, NAVY, "white", stroke=LINE, pad=12, h=48, mono=True, bold=False)
            x += w
            if i < len(names) - 1 or r in ends:
                f.arrow([(x + 4, y + 24), (x + 24, y + 24)], MUTED, sw=3)
                x += 32
        if r in ends:
            x += f.pill(x, y, ends[r], 21, "white", c, pad=12, h=48, mono=True)
        if x > 1840:
            WARNINGS.append(f"{f.name}: row {r} width {x}")
    f.card(85, 750, 860, 140, "끊겼을 때", [("after=<마지막 seq>로 새 EventSource 연결", {}),
                                         ("heartbeat · sse_max_seconds 지나면 닫고 다시 연결", {"size": 21})], c, ts=26,
           ls=22)
    f.card(975, 750, 860, 140, "언제 닫나", [("WAITING_APPROVAL: approval_required 뒤 stream_paused", {"size": 21}),
                                         ("COMPLETED: run_completed 뒤 stream_end", {"size": 21})], c, ts=26, ls=22)
    return f


def stage04_03():
    f = Fig("ss01_stage04_03_langsmith_trace", "4", "03", "LangSmith에서 찾을 run 이름",
            "명령마다 루트 run 이름이 정해져 있다. 이벤트 실행은 단계(phase)마다 따로 남고 metadata로 이어진다.",
            "본인 프로젝트(SS01_LANGSMITH_PROJECT)에서 safetymate_initial을 열어 Tool run 순서를 본다.")
    c = f.color
    f.rect(85, 300, 880, 590, fill="white")
    f.text(115, 345, "명령  →  루트 run 이름", 27, NAVY, True)
    rows = [("1", "knowledge.ps1 -Search", "ss01_retrieval", "retriever run"),
            ("2", "ask.ps1 -Question", "ss01_basic_agent", "basic_rag_agent"),
            ("3", "replay-event.ps1 · 화면 제출", "safetymate_initial", "첫 실행"),
            ("3", "(ACTION인데 요청 누락 시)", "safetymate_nudge", "재지시"),
            ("3", "승인 · 거절 후", "safetymate_resume", "같은 thread_id"),
            ("4", "evaluate.ps1 (선택)", "ss01_eval_deep_agent", "· ss01_eval_single_call"),
            ("4", "compare.ps1", "Agent: DB 기록 읽기", "Single-call: 모델 1회")]
    for i, (st, cmd, name, note) in enumerate(rows):
        y = 372 + i * 72
        col = STAGES[st][0]
        f.rect(105, y, 840, 62, fill=STAGES[st][1], rx=12)
        f.pill(117, y + 13, f"S{st}", 18, "white", col, pad=10, h=36)
        f.text(185, y + 40, cmd, 21, NAVY, maxw=330)
        f.text(530, y + 29, name, 21, col, True, mono=not name.startswith("Agent"), maxw=400)
        f.text(530, y + 55, note, 20, TEXT2, maxw=400)
    # 트리
    f.rect(1005, 300, 830, 590, fill=f.tint, stroke=c, sw=3)
    f.text(1035, 345, "safetymate_initial 안을 펼치면 (예)", 27, c, True)
    tree = [(0, "safetymate_initial", True), (1, "model → get_case_context", False), (1, "model → write_todos", False),
            (1, "task: research-analyst", True), (2, "search_safety_documents ×1~3", False),
            (2, "write_file /research.md", False), (1, "task: safety-analyst", True),
            (2, "get_existing_assessment · write_file", False), (1, "write_file /safety_report.md", False),
            (1, "submit_decision", False), (1, "send_review_request ⏸ interrupt", True)]
    for i, (d, t, b) in enumerate(tree):
        y = 392 + i * 37
        f.text(1040 + d * 36, y, ("└ " if d else "") + t, 21, NAVY, b, mono=True, maxw=770 - d * 36)
    f.rect(1030, 808, 780, 64, fill="white", rx=12)
    f.text(1050, 836, "metadata: ss01_run_id · thread_id · event_id · phase", 20, NAVY, mono=True, maxw=740)
    f.text(1050, 862, "tags: ss01 · safetymate · initial | resume", 20, TEXT2, mono=True, maxw=740)
    return f


def stage04_04():
    f = Fig("ss01_stage04_04_agent_vs_single_call", "4", "04", "Deep Agent는 Single-call보다 무엇을 더 하나",
            "같은 이벤트·같은 판단 기준·같은 검색기·같은 서버 검증에서 구조만 다르게 해 비교한다.",
            "compare.ps1 -Event E01_scaffold_fall_v1.json 의 [1] 입력 조건이 모두 '같음'인지 먼저 본다.")
    c = f.color
    f.card(85, 300, 660, 300, "Deep Agent (STAGE 2·3)", ["write_todos 계획", "research → safety Subagent 위임",
                                                       "여러 번 검색 · 중간 파일", "submit_decision → 승인 대기 · 재개"],
           STAGES["2"][0], ts=29, ls=24)
    f.card(85, 625, 660, 265, "Single-call (baseline.py)", ["검색 1회 (K=8)", "모델 1회 · with_structured_output",
                                                          "계획·Subagent·파일·승인 없음"], MUTED, ts=29, ls=24,
           tag="TODO 4-5")
    f.rect(790, 300, 1045, 590, fill="white")
    f.text(820, 345, "compare.ps1  [2] 결과 표", 27, NAVY, True)
    f.text(1385, 345, "Deep Agent", 23, STAGES["2"][0], True, "middle")
    f.text(1665, 345, "Single-call", 23, MUTED, True, "middle")
    rows = ["판단", "사유 코드", "모델 호출", "도구 호출", "검색 근거 수", "총 토큰", "처리 시간(승인 대기 제외)"]
    for i, r in enumerate(rows):
        y = 368 + i * 58
        f.rect(810, y, 1005, 50, fill=BG if i % 2 == 0 else "white", rx=8)
        f.text(830, y + 34, r, 23, NAVY, maxw=420)
        f.text(1385, y + 34, "측정값", 21, FAINT, anchor="middle")
        f.text(1665, y + 34, "측정값", 21, FAINT, anchor="middle")
    f.rect(810, 785, 1005, 88, fill=f.tint, rx=12)
    f.text(830, 820, "같은 판단이 나오면: 추가 토큰·시간이 무엇을 샀는지 본다", 22, c, True, maxw=965)
    f.text(830, 855, "(계획 · 위임 · 중간 산출물 · 승인 대기 · 재개)", 21, NAVY, maxw=965)
    return f


def stage04_05():
    f = Fig("ss01_stage04_05_sse_push_vs_polling", "4", "05", "SSE는 push일까, polling일까?",
            "브라우저는 연결 하나로 받기만 하고(push), 서버는 그 뒤에서 run_events를 0.5초마다 조회한다(polling).",
            "Live 실행 중 Network 탭을 stream으로 거르면 요청 1개가 열린 채 남고 새로 생기지 않는다.")
    c = f.color
    ways = [("Polling", None, False, ["브라우저가 몇 초마다 다시 묻는다", "\"새 기록 있어요?\" → \"아직요\" 반복",
                                      ("요청: 계속 새로 · 방향: 묻고 답함", {"color": TEXT2})]),
            ("SSE", "SafetyMate", True, ["브라우저가 연결을 열어 둔다(끊기면 다시)", "새 기록이 생기면 서버가 보낸다",
                                         ("요청: 연결 1개 · 방향: 서버 → 브라우저", {"color": TEXT2})]),
            ("WebSocket", None, False, ["연결 한 번, 양쪽이 아무 때나 보낸다", "채팅·게임처럼 주고받을 때",
                                        ("요청: 1번 · 방향: 양방향", {"color": TEXT2})])]
    for i, (t, tag, hl, ls) in enumerate(ways):
        f.card(85 + i * 595, 295, 560, 215, t, ls, c if hl else MUTED, ts=30, ls=24, hl=hl, tag=tag)
    f.text(85, 600, "SafetyMate의 실제 구현 · 브라우저 쪽은 push, 서버 안쪽은 DB polling", 26, NAVY, True)
    boxes = [("Agent 실행", ["백엔드(runs.py) 또는 CLI", "emit() → 한 줄씩 기록"], MUTED, False),
             ("PostgreSQL", [("run_events", {"mono": True, "bold": True}), "seq 순서로 쌓임"], STAGES["1"][0], False),
             ("FastAPI stream()", ["새 행 → to_sse", ("TODO 4-2", {"bold": True})], c, True),
             ("브라우저", ["EventSource 1개", ("useRunStream.ts", {"mono": True, "size": 21})], STAGES["1"][0], False)]
    for i, (t, ls, col, hl) in enumerate(boxes):
        f.card(85 + i * 460, 635, 370, 165, t, ls, col, ts=28, ls=23, hl=hl)
    f.arrow([(459, 717), (541, 717)], MUTED)                       # Agent → DB 쓰기
    f.arrow([(1001, 695), (919, 695)], c, dash="10 7")              # FastAPI → DB 조회
    f.arrow([(919, 740), (1001, 740)], c, dash="10 7")              # DB → FastAPI 새 행
    f.arrow([(1379, 717), (1461, 717)], c, sw=6)                    # FastAPI → 브라우저 push
    f.pill(500, 830, "기록(쓰기)", 21, NAVY, "white", stroke=LINE, pad=14, h=42, anchor="middle")
    f.pill(960, 830, "polling · 0.5초마다 조회", 21, c, "white", stroke=c, pad=14, h=42, anchor="middle")
    f.pill(1420, 830, "push · 새 행이 생기면 보냄", 21, "white", c, pad=14, h=42, anchor="middle")
    f.text(1835, 600, "새 행 없음 → 약 15초마다 heartbeat · 연결은 최대 15분", 21, TEXT2, anchor="end")
    return f


def advanced_01():
    f = Fig("ss01_advanced_01_hackathon_architecture", "A", "01", "해커톤 경로: 직접 만든 A → 라이브러리 B",
            "경로 A는 그대로 두고 경로 B를 새 파일로 더한다. 바꾸는 것은 부품이고 정책은 같게 유지한다.",
            "hackathon.ps1 -Compare D05 로 두 경로의 청크 수·경계 차이를 숫자로 본다.")
    c = f.color
    ca = STAGES["1"][0]
    f.text(390, 330, "경로 A · 1교시 직접 구현", 27, ca, True, "middle")
    f.text(1530, 330, "경로 B · LangChain · LangGraph", 27, c, True, "middle")
    f.text(960, 330, "같게 유지", 25, NAVY, True, "middle")
    rows = [("pypdf PdfReader", "indexing/loader.py", "PyPDFLoader", "page는 0부터 → +1", "정규화·가림·30자"),
            ("문단→문장→고정 길이", "indexing/chunker.py", "RecursiveCharacterTextSplitter", "800자 / 겹침 120자",
             "쪽 경계 유지"),
            ("chunk_id: D05-p001-c00", "표식 c (chunker)", "chunk_id: D05-p001-l00", "표식 l · A를 덮어쓰지 않음",
             "content_hash"),
            ("함수 호출 순서", "decisions.py 서버 규칙", "LangGraph StateGraph", "ingest_graph · query_graph",
             "근거 없으면 HOLD")]
    for i, (a1, a2, b1, b2, same) in enumerate(rows):
        y = 350 + i * 114
        f.card(85, y, 610, 102, a1, [a2], ca, ts=25, ls=22)
        f.card(1225, y, 610, 102, b1, [b2], c, ts=25, ls=22, hl=True)
        f.arrow([(699, y + 51), (745, y + 51)], MUTED, sw=3, head=False)
        f.arrow([(1175, y + 51), (1219, y + 51)], MUTED, sw=3, head=False)
        f.pill(960, y + 28, same, 21, NAVY, "white", stroke=LINE, pad=16, h=46, anchor="middle")
    f.rect(85, 808, 1750, 82, fill="white", stroke=c, sw=2, dash="12 8")
    f.text(110, 842, "기존 Deep Agent 대응 (-DescribeAgent)", 22, c, True)
    f.text(110, 876, "노드 순서 ↔ write_todos · 노드 분리 ↔ task Subagent · interrupt_before ↔ interrupt_on · "
           "checkpointer ↔ PostgresSaver", 21, NAVY, maxw=1700)
    f.text(1810, 842, "설치: requirements-advanced.txt", 20, TEXT2, anchor="end")
    return f


def advanced_02():
    f = Fig("ss01_advanced_02_model_routing", "A", "02", "역할별 모델 선택 (선택 실험)",
            "역할마다 .env 변수 하나로 모델을 바꾼다. 비워 두면 CHAT_MODEL 하나로 모든 역할을 처리한다(기본 실습).",
            "모델을 바꿔도 도구·프롬프트·서버 규칙·승인은 그대로다. 결과는 기본 실습과 따로 기록한다.")
    c = f.color
    f.card(85, 300, 560, 590, ".env", [("CHAT_MODEL=gpt-6-luna", {"mono": True, "size": 21}), ("", {}),
                                      ("SS01_COORDINATOR_MODEL=", {"mono": True, "size": 21}),
                                      ("SS01_RESEARCH_MODEL=", {"mono": True, "size": 21}),
                                      ("SS01_SAFETY_MODEL=", {"mono": True, "size": 21}), ("", {}),
                                      ("비운 역할 → CHAT_MODEL", {"color": TEXT2}),
                                      ("claude-* → ANTHROPIC_API_KEY", {"mono": True, "size": 20}),
                                      ("  키 없으면 실행 전에 멈춤", {"color": TEXT2}), ("", {}),
                                      ("예 (본인 키·비용으로만)", {"bold": True}),
                                      ("SS01_RESEARCH_MODEL=gpt-6.2-sol", {"mono": True, "size": 20}),
                                      ("SS01_SAFETY_MODEL=claude-sonnet-5-5", {"mono": True, "size": 20})],
           c, ts=30, ls=23, gap=1.4)
    f.arrow([(649, 595), (700, 595)], c)
    f.card(710, 470, 380, 250, "role_models()", ["세 역할이 모두 같으면", "None → 단일 모델 경로", "다르면 역할별 객체",
                                                 ("Trace metadata: role_models", {"color": TEXT2, "size": 20})],
           c, ts=27, ls=22, hl=True)
    roles = [("Coordinator", "SS01_COORDINATOR_MODEL", "계획·위임·판단 제출·보고서"),
             ("research-analyst", "SS01_RESEARCH_MODEL", "근거 검색·요약"),
             ("safety-analyst", "SS01_SAFETY_MODEL", "위험 분석")]
    for i, (r, v, job) in enumerate(roles):
        y = 300 + i * 200
        f.card(1195, y, 640, 180, r, [(v, {"mono": True, "size": 21}), job], STAGES["2"][0], ts=28, ls=22)
        f.arrow([(1140, y + 90), (1185, y + 90)], c, sw=4)
    f.arrow([(1094, 595), (1140, 595)], c, sw=4, head=False)
    f.arrow([(1140, 390), (1140, 790)], c, sw=4, head=False)
    return f


def advanced_03():
    f = Fig("ss01_advanced_03_always_on_scheduling", "A", "03", "상시 수집: 공지를 주기적으로 읽어 이벤트로",
            "선택 심화 · Phase 2 개념이다. 기본 Kit 실습은 replay-event.ps1로 이벤트를 직접 도착시킨다.",
            "collect-notices.ps1 -Once -Snapshot 1(기준선) → -Snapshot 2 순서로 분류 결과를 본다.")
    c = f.color
    f.card(85, 300, 420, 300, "출처", [("fixture", {"mono": True, "bold": True}), "합성 스냅샷 · 외부 요청 없음",
                                     ("moel-notice", {"mono": True, "bold": True}),
                                     ("moel-lawinfo", {"mono": True, "bold": True}), "공식 RSS · -Source로 고를 때만"],
           c, ts=28, ls=22, gap=1.35)
    f.arrow([(509, 450), (560, 450)], c)
    f.card(570, 300, 480, 300, "collect_once()", [("-Once : 한 번 읽기", {"mono": True, "size": 21}),
                                                 ("-Watch -Interval 300", {"mono": True, "size": 21}),
                                                 "  주기 폴링(초)", "상태는 DB에만 · 재시작 안전", "실패 시 이전 상태 보존"],
           c, ts=28, ls=22, hl=True, gap=1.35)
    f.arrow([(1054, 450), (1105, 450)], c)
    f.rect(1115, 300, 720, 300, fill="white")
    f.text(1140, 345, "항목 분류", 28, c, True)
    cls = [("BASELINE", "첫 수집 · 알림 없음"), ("NEW", "v1 등록"), ("MATERIAL", "version+1"), ("RESOLVED", "version+1"),
           ("NON_MATERIAL", "기록만 · 전달 안 함"), ("DUPLICATE", "무시"), ("STALE", "무시")]
    for i, (k, v) in enumerate(cls):
        col_x = 1140 + (i % 2) * 345
        y = 370 + (i // 2) * 54
        f.pill(col_x, y, k, 18, "white", c if i in (1, 2, 3) else MUTED, pad=10, h=32, mono=True)
        f.text(col_x + tw(k, 18, True) + 32, y + 24, v, 19, NAVY, maxw=345 - tw(k, 18, True) - 40)
    f.arrow([(1475, 604), (1475, 655)], c)
    f.card(1115, 663, 720, 227, "전달 (선택 · 기본 꺼짐)", [("-DispatchUser u-construction", {"mono": True, "size": 21}),
                                                     "runs.submit_event → pre_gate", "STAGE 3 흐름을 그대로 재사용"],
           STAGES["3"][0], ts=27, ls=22)
    f.rect(85, 640, 965, 250, fill="white", stroke=c, sw=2, dash="12 8")
    f.text(110, 685, "Phase 2 개념 · Kit에 없는 것", 26, c, True)
    for i, t in enumerate(["OS 스케줄러(작업 스케줄러·cron)로 -Once 주기 실행", "웹훅 등 푸시형 수신(event-driven)",
                           "항상 켜진 서버에서 수집 + 승인 알림 운영"]):
        f.text(110, 730 + i * 44, "· " + t, 23, NAVY, maxw=920)
    f.text(110, 868, "기본 실습에서는 다루지 않는다", 21, TEXT2)
    return f


def advanced_04():
    f = Fig("ss01_advanced_04_single_call_vs_deep_agent_measured", "A", "04", "같은 질문 9개, 두 방식의 실측 결과",
            "2026-12-15 · gpt-6-luna · 기본 색인 · 9사례 × 2방식 = 18회 · 1회 측정 · 채점 방식 v1",
            "이 표는 '질문 하나에 답하기'만 잰다. 승인·재개가 있는 업무의 가치는 재지 않는다.")
    sc, dc = STAGES["1"][0], STAGES["2"][0]

    def pair(x, y, w, title, rows, note=None):
        f.rect(x, y, w, 290 if note else 262, fill="white")
        f.text(x + 30, y + 48, title, 28, NAVY, True, maxw=w - 60)
        for i, (lab, val, frac, col) in enumerate(rows):
            yy = y + 78 + i * 84
            f.text(x + 30, yy + 34, lab, 23, col, True)
            bw = w - 30 - 180 - 190
            f.rect(x + 200, yy + 8, bw, 36, fill="#E8EEF3", rx=8)
            f.rect(x + 200, yy + 8, max(bw * frac, 6), 36, fill=col, rx=8)
            f.text(x + w - 24, yy + 37, val, 28, NAVY, True, anchor="end")
        if note:
            f.text(x + 30, y + 268, note, 21, TEXT2, maxw=w - 60)
    s, d = "Single-call", "Deep Agent"
    # 정확도: 분모가 서로 다르므로 분수로 적는다
    pair(85, 296, 570, "판단 정확도", [(s, "7/9", 7 / 9, sc), (d, "6/9", 6 / 9, dc)])
    pair(675, 296, 570, "필수 사실", [(s, "10/12", 10 / 12, sc), (d, "6/12", 6 / 12, dc)])
    pair(1265, 296, 570, "인용 정확도", [(s, "12/16", 12 / 16, sc), (d, "9/11", 9 / 11, dc)])
    top = 204640
    pair(85, 578, 865, "입력 토큰 합계", [(s, "15,692", 15692 / top, sc), (d, "204,640", 1, dc)],
         "약 13배 · 검색 결과와 지시문을 호출마다 다시 읽는다")
    pair(970, 578, 865, "처리 시간 합계", [(s, "21초", 21.05 / 93.33, sc), (d, "93초", 1, dc)],
         "약 4.4배 · 모델 호출 9회 대 40회")
    return f


def advanced_05():
    f = Fig("ss01_advanced_05_when_to_use_deep_agents", "A", "05", "Deep Agents는 언제 사용해야 하는가?",
            "작은 구조에서 시작한다. 오른쪽으로 갈수록 할 수 있는 일과 비용이 함께 늘어난다.",
            "\"Agent가 더 똑똑한가?\"가 아니라 \"이 업무에 어떤 기능이 꼭 필요한가?\"를 묻는다.")
    cols = [("1", "Single-call", "검색 1회 + 모델 1회",
             ["질문 하나, 답 하나", "근거가 한두 곳에 있음", "빠르고 싸야 함"], "작업발판 폭 기준은?", "토큰 적음 · 기다림 짧음"),
            ("4", "고정 워크플로", "순서를 코드가 정함 (LangGraph)",
             ["단계와 순서가 늘 같음", "분기 조건을 코드로 적을 수 있음", "승인·재개도 넣을 수 있음"],
             "매일 같은 점검표 만들기", "호출 수를 예측할 수 있음"),
            ("2", "Deep Agent", "순서를 모델이 정함",
             ["조사할 내용이 미리 정해지지 않음", "계획·역할 분담·중간 파일이 필요", "상태 유지·승인·추적까지 이어짐"],
             "새 사고 공지 → 조사 → 보고 → 승인", "토큰 많음 · 실행마다 다름")]
    for i, (k, t, sub, when, ex, cost) in enumerate(cols):
        col, tint, _ = STAGES[k]
        x, w = 85 + i * 590, 570
        f.rect(x, 296, w, 400, fill="white", stroke=col if k == "2" else None, sw=3)
        f.rect(x, 296, w, 92, fill=col, rx=22)
        f.rect(x, 350, w, 38, fill=col, rx=0)
        f.text(x + 28, 338, t, 31, "white", True)
        f.text(x + 28, 373, sub, 22, "white", maxw=w - 50)
        for j, ln in enumerate(when):
            f.text(x + 28, 436 + j * 42, "· " + ln, 24, NAVY, maxw=w - 50)
        f.rect(x + 20, 560, w - 40, 56, fill=tint, rx=14)
        f.text(x + 38, 596, "예: " + ex, 23, col, True, maxw=w - 72)
        f.text(x + 28, 662, "비용: " + cost, 23, TEXT2, maxw=w - 50)
        if i < 2:
            f.arrow([(x + w + 1, 470), (x + w + 19, 470)], MUTED, 4)
    f.rect(85, 716, 1750, 176, fill="white")
    f.text(115, 760, "Deep Agent에 돈을 쓸 이유가 있는지 묻는 6가지", 27, STAGES["2"][0], True)
    qs = ["계획을 실행 중에 바꿔야 하는가", "역할을 나눌 만큼 일이 다른가", "외부 도구를 여러 번 불러야 하는가",
          "중간 산출물을 남겨야 하는가", "사람 승인 뒤 이어서 해야 하는가", "누가 왜 했는지 추적해야 하는가"]
    for i, q in enumerate(qs):
        f.text(115 + (i % 3) * 572, 810 + (i // 3) * 50, f"{'①②③④⑤⑥'[i]} {q}", 25, NAVY, maxw=560)
    return f


FIGS = {"overview": [overview_01],
        "stage02": [stage02_01, stage02_02, stage02_03, stage02_04, stage02_05],
        "stage03": [stage03_01, stage03_02, stage03_03, stage03_04],
        "stage04": [stage04_01, stage04_02, stage04_03, stage04_04, stage04_05],
        "advanced": [advanced_01, advanced_02, advanced_03, advanced_04, advanced_05]}


def find_browser() -> str | None:
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(p):
            return p
    return shutil.which("chrome") or shutil.which("msedge") or shutil.which("chromium")


def to_png(browser: str, svg: Path) -> None:
    png = svg.with_suffix(".png")
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--window-size={W},{H}", f"--screenshot={png}", svg.resolve().as_uri()],
                   check=True, capture_output=True, timeout=120)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--png", action="store_true")
    ap.add_argument("--only", default=None, help="폴더 이름(overview, stage02, …) 또는 파일 이름 일부")
    a = ap.parse_args()
    browser = find_browser() if a.png else None
    if a.png and not browser:
        print("Chrome/Edge를 찾지 못해 PNG를 만들지 않습니다.")
    for folder, fns in FIGS.items():
        for fn in fns:
            fig = fn()
            if a.only and a.only not in folder and a.only not in fig.name:
                continue
            out = ROOT / folder / f"{fig.name}.svg"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(fig.svg(), encoding="utf-8")
            if browser:
                to_png(browser, out)
            print("wrote", out.relative_to(ROOT))
    for w in WARNINGS:
        print("WARN", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
