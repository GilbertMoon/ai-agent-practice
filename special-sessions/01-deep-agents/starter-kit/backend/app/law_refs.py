"""법령 조항 표기의 구조화·정규화·근거 대조.

이전 방식은 "제N조" 문자열만 공백을 지워 인용 원문에 있는지 봤다. 그래서 다음 문제가 있었다.
- 법령명을 보지 않음: 「산업안전보건법」 제38조와 안전보건규칙 제38조를 같은 것으로 판단(오인정).
- 항·호를 보지 않음: 제42조제9항처럼 없는 항을 붙여도 통과(오인정).
- 범위 표기(제42조 ~ 제49조), 원문자 항(①), 약칭(안전보건규칙·산안법)을 몰라 정상 표기를 미확인으로 판단(오탐).

이 모듈은 표기를 (법령, 조, 조의, 항, 호)로 구조화해 이번 실행에서 실제 검색된 근거 원문과 대조한다.
서로 다른 법령·조항을 같다고 보지 않도록, 법령명이 명시된 표기는 근거 원문에서 같은 법령 문맥으로 나와야 인정한다.
한계: 조항이 근거에 있다는 것만 확인한다. 조항 내용(수치·의무)과 생성 문장의 상충은 판정하지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_QUOTES = re.compile(r"[「」｢｣『』〈〉<>\"'“”‘’()（）]")
_SPACE = re.compile(r"\s+")

# 공백·괄호를 지운 표기 → 정식 법령 키
_ALIASES = {
    "산업안전보건기준에관한규칙": "산업안전보건기준에관한규칙",
    "산업안전보건기준규칙": "산업안전보건기준에관한규칙",
    "안전보건기준규칙": "산업안전보건기준에관한규칙",
    "안전보건규칙": "산업안전보건기준에관한규칙",
    "산업안전보건법": "산업안전보건법",
    "산안법": "산업안전보건법",
    "중대재해처벌등에관한법률": "중대재해처벌등에관한법률",
    "중대재해처벌법": "중대재해처벌등에관한법률",
    "건설기술진흥법": "건설기술진흥법",
    "건진법": "건설기술진흥법",
    "시설물의안전및유지관리에관한특별법": "시설물의안전및유지관리에관한특별법",
    "시설물안전법": "시설물의안전및유지관리에관한특별법",
    "지하안전관리에관한특별법": "지하안전관리에관한특별법",
    "지하안전법": "지하안전관리에관한특별법",
}
# '…에 관한 특별법'처럼 일반 패턴이 법령명 앞부분을 놓친 경우: 서로 다른 법령을 합치지 않도록 법령 미상(None)으로 둔다
_TRUNCATED = re.compile(r"^(관한|대한|따른|위한|의한|관하여|대하여)")
_NOT_LAW = {"방법", "공법", "기법", "작업법", "해법", "용법", "시험법", "측정법", "분석법", "계산법", "산정법", "평가법",
            "구조법", "설계법", "시공법", "공정법", "처리법", "보호법", "대처법", "예방법"}
# 작업 방법을 뜻하는 '-법' 명사(근거 원문에서 법령명으로 오인돼 LAW_MISMATCH를 만들지 않도록).
# 실제 법령명(예: 평생교육법)을 지우지 않도록 끝 단어 전체가 일치할 때만 적용한다(R05 R5C-03).
_NOT_LAW_WORD = {"조립법", "보관법", "체결법", "운반법", "사용법", "해체법", "설치법", "취급법", "점검법", "검사법",
                 "접합법", "용접법", "결속법", "고정법", "적재법", "운전법", "조작법", "착용법", "소화법", "처치법",
                 "인양법", "보강법", "배치법", "표기법", "표시법", "산출법", "환산법", "추정법", "판정법", "확인법"}
# 모델이 본 근거 원문 범위(search_safety_docs가 청크를 700자로 잘라 보여 준다). 모델이 보지 못한 뒷부분으로
# 표기를 '확인'하지 않도록 대조도 같은 범위에서 한다. tools.py·baseline.py가 이 값을 쓴다.
MODEL_VIEW_CHARS = 700
_JOSA = re.compile(r"(은|는|이|가|을|를|의|에|에서|와|과|로|으로|및|등|따라|따른)$")

_SFX = r"(?:\s*시행\s*(?:령|규칙))?"
_KNOWN = "|".join(sorted((r"\s*".join(map(re.escape, k)) for k in _ALIASES), key=len, reverse=True))
# 일반 법령명: (선택) 앞 단어 1개 + 한글 2~15자 + 법/법률. 앞 단어가 조사로 끝나면 canonical_law에서 떼어 낸다.
_GENERIC = r"(?:[가-힣]{1,10}\s)?[가-힣]{1,15}(?:법률|법)"
LAW_NAME = re.compile(rf"[「｢『]?\s*(?:{_KNOWN}|(?:같은|동)\s*법|{_GENERIC})\s*[」｣』]?{_SFX}")

_ART = r"제\s*(?P<art>\d{1,4})\s*조(?:\s*의\s*(?P<sub>\d{1,3}))?"
# 생성 텍스트 추출용: '제'를 생략한 '산업안전보건법 38조'도 잡는다. 단 '2인 1조' 같은 일반 표현을 잡지 않도록
# '제'가 없으면 법령명이 바로 앞에 있을 때만 조항으로 본다(extract에서 확인).
# '제'가 있으면 뒤 글자와 무관하게 조항이다('제999조기준'도 추출, R05 R5C-01). '제'가 없으면 숫자 앞에 숫자·구두점이 없고
# 뒤가 공백·구두점·조사(의·에·및·와·과·항·호 등)일 때만 후보로 본다('30조원'·'3조각' 제외, R5C-02).
# '제'가 없으면 숫자 앞에 숫자·구두점이 없고 '조' 바로 뒤가 금액·조각 표현('조원'·'조각')이 아닐 때 후보로 본다.
# 후보는 extract에서 법령명이 바로 앞에 있을 때(조사·괄호 등 뒤 글자 무관) 또는 앞 조항에 이어 나열될 때만 조항이다(R05b).
_ART_LOOSE = (r"(?:제\s*|(?<![\d,.])(?=\d{1,4}\s*조(?!원|각)))"
              r"(?P<art>\d{1,4})\s*조(?:\s*의\s*(?P<sub>\d{1,3}))?")
# 나열(법령명 없이 앞 조항에 이어 오는 'N조')은 뒤가 나열·문장 경계일 때만 조항으로 본다('1조 2교대'·'3조 원' 제외)
_LIST_END = re.compile(r"\s*(?:[,·)」』.~]|및|와|과|에|의|은|는|을|를|이|가|도|$)")
_TAIL = r"(?:\s*(?:제\s*)?(?P<para>\d{1,3})\s*항)?(?:\s*(?:제\s*)?(?P<item>\d{1,3})\s*호)?"
ARTICLE = re.compile(_ART_LOOSE + _TAIL)
ART_ONLY = re.compile(_ART)
_ART_LOOSE_ONLY = re.compile(_ART_LOOSE)
# 근거 원문의 다음 조문 머리('제43조(추락의 방지)'): 항·호 확인은 이 앞까지만 본다
_NEXT_HEADING = re.compile(r"제\s*\d{1,4}\s*조(?:\s*의\s*\d{1,3})?\s*[(（]")
_RANGE = re.compile(r"제\s*(\d{1,4})\s*조\s*(?:~|∼|-|–|부터)\s*제\s*(\d{1,4})\s*조")
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def canonical_law(raw: str | None, previous: str | None = None) -> str | None:
    """법령 표기 → 정식 키(공백 없는 정식 명칭 + 시행령/시행규칙). 판단할 수 없으면 None(예: 단독 '법')."""
    if not raw:
        return None
    words = _QUOTES.sub(" ", raw).split()
    sfx = ""
    if words and words[-1] in ("시행령", "시행규칙"):
        sfx, words = words[-1], words[:-1]
    elif words:
        m = re.search(r"(시행령|시행규칙)$", words[-1])
        if m and m.start() > 0:
            sfx, words[-1] = m.group(1), words[-1][: m.start()]
    t = "".join(words)
    # '및 동법 시행령', '및 같은법'처럼 앞 단어(접속·조사)가 붙어 잡혀도 같은 법령 참조로 본다.
    if words and (words[-1] in ("같은법", "동법") or words[-2:] in (["같은", "법"], ["동", "법"])):
        if not previous:
            return None
        return re.sub(r"(시행령|시행규칙)$", "", previous) + sfx
    for alias in sorted(_ALIASES, key=len, reverse=True):     # 공백 변형·'…에 따른 산업안전보건법' 등 앞 군더더기
        if t.endswith(alias):
            return _ALIASES[alias] + sfx
    # '사업주는 OO법'처럼 앞 단어가 조사로 끝나면 그 단어는 법령명이 아니다
    while len(words) > 1 and _JOSA.search(words[0]):
        words = words[1:]
    t = "".join(words)
    if any(t.endswith(n) for n in _NOT_LAW) or (words and words[-1] in _NOT_LAW_WORD) or len(t) < 3 \
            or _TRUNCATED.match(t):
        return None
    return t + sfx


@dataclass(frozen=True)
class LawRef:
    law: str | None          # 정식 법령 키(없으면 None: 법령 미표기)
    article: int
    sub: int | None          # 제N조의M 의 M
    para: int | None         # 항
    item: int | None         # 호
    start: int
    end: int
    art_end: int             # '제N조(의M)'가 끝나는 위치(항·호 앞)
    raw: str

    @property
    def label(self) -> str:
        s = f"제{self.article}조" + (f"의{self.sub}" if self.sub else "")
        s += (f"제{self.para}항" if self.para else "") + (f"제{self.item}호" if self.item else "")
        return (f"{self.law} " if self.law else "") + s


def _law_mentions(text: str, lo: int = 0, hi: int | None = None, previous: str | None = None):
    hi = len(text) if hi is None else hi
    for m in LAW_NAME.finditer(text, lo, hi):
        key = canonical_law(m.group(0), previous)
        if key:
            s = m.start()
            # 일반 패턴이 앞 단어('사업주는 ')까지 잡았고 그 단어를 떼어도 같은 법령이면, 표기 시작을 법령명으로 옮긴다.
            # 미확인 표기 삭제 때 문장 주어가 함께 지워지지 않게 한다.
            first = re.match(r"[「｢『]?\s*[가-힣]+\s+", m.group(0))
            if first and canonical_law(m.group(0)[first.end():], previous) == key:
                s += first.end()
            while s < m.end() and text[s].isspace():     # 앞 공백은 표기에 넣지 않는다(삭제 시 띄어쓰기 보존)
                s += 1
            yield key, s, m.end()
            previous = key


def extract(text: str | None) -> list[LawRef]:
    """생성 텍스트에서 법령 조항 표기를 순서대로 뽑는다.
    법령명은 조항 바로 앞(공백·닫는 괄호만 사이에 있음)에 있거나, 같은 문장 안 앞 표기의 법령을 이어받는다
    (예: '안전보건규칙 제42조 및 제43조' → 둘 다 안전보건규칙). 이어받을 법령이 없으면 법령 미표기(None)."""
    t = text or ""
    refs: list[LawRef] = []
    carry: str | None = None
    last_end = 0
    for m in ARTICLE.finditer(t):
        if re.search(r"[.!?\n。]", t[last_end:m.start()]):
            carry = None                      # 문장이 바뀌면 이어받지 않는다
        law, start, adjacent = carry, m.start(), False
        for key, s, e in _law_mentions(t, max(last_end, m.start() - 45), m.start(), carry):
            if re.fullmatch(r"[\s」｣』)]*", t[e:m.start()]):
                law, start, adjacent = key, s, True
        listed = bool(refs) and carry is not None and refs[-1].end == last_end \
            and re.fullmatch(r"[\s,·및와과~∼–-]*", t[last_end:m.start()]) is not None \
            and _LIST_END.match(t, m.end()) is not None
        if not t.startswith("제", m.start()) and not adjacent and not listed:
            # '제' 없는 'N조'는 법령명이 바로 앞에 있거나, 앞 조항 표기에 이어 나열될 때만 조항('2인 1조' 등 제외)
            continue
        refs.append(LawRef(law=law, article=int(m["art"]), sub=int(m["sub"]) if m["sub"] else None,
                           para=int(m["para"]) if m["para"] else None, item=int(m["item"]) if m["item"] else None,
                           start=start, end=m.end(), art_end=_ART_LOOSE_ONLY.match(t, m.start()).end(),
                           raw=t[start:m.end()]))
        carry = law
        last_end = m.end()
    return refs


# ---------------------------------------------------------------- 근거 대조
@dataclass
class Check:
    ref: LawRef
    status: str                     # VERIFIED | ARTICLE_ONLY | LAW_MISMATCH | NOT_FOUND
    chunk_id: str | None = None
    note: str = ""


@dataclass
class _Occ:
    chunk_id: str
    law: str | None                 # 근거 원문에서 이 조항 바로 앞(150자 안)의 법령
    tail: str                       # 조항 뒤 원문(항·호 확인용)
    chunk_laws: set = field(default_factory=set)


def _nearest_law(text: str, pos: int) -> str | None:
    law = None
    for key, _, _ in _law_mentions(text, max(0, pos - 150), pos):
        law = key
    return law


def _occurrences(evidence: dict[str, dict], article: int, sub: int | None) -> list[_Occ]:
    out: list[_Occ] = []
    for cid, c in evidence.items():
        text = (c.get("text") or "")[:MODEL_VIEW_CHARS]
        laws = {k for k, _, _ in _law_mentions(text)}
        for m in _ART_LOOSE_ONLY.finditer(text):
            if int(m["art"]) == article and (int(m["sub"]) if m["sub"] else None) == sub:
                if not text.startswith("제", m.start()) and not any(
                        re.fullmatch(r"[\s」｣』)]*", text[e:m.start()])
                        for _, _, e in _law_mentions(text, max(0, m.start() - 45), m.start())):
                    continue      # '제' 없는 'N조'는 법령명이 바로 앞에 있을 때만 조항(추출 규칙과 같게)
                tail = text[m.end():m.end() + 600]
                nxt = _NEXT_HEADING.search(tail)
                out.append(_Occ(cid, _nearest_law(text, m.start()), tail[: nxt.start()] if nxt else tail, laws))
        if sub is None:
            for m in _RANGE.finditer(text):
                a, b = int(m.group(1)), int(m.group(2))
                if a < article < b and b - a <= 40:      # 양 끝은 위 ART_ONLY에서 이미 잡힘
                    out.append(_Occ(cid, _nearest_law(text, m.start()), "", laws))
    return out


def _has_para(tail: str, n: int) -> bool:
    # 조 바로 뒤 '2항'(제 생략), 본문의 '제2항', 원문자 ②
    return bool(re.match(rf"\s*(?:제\s*)?{n}\s*항", tail) or re.search(rf"제\s*{n}\s*항", tail)) \
        or (n <= len(_CIRCLED) and _CIRCLED[n - 1] in tail)


def _has_item(tail: str, n: int) -> bool:
    return bool(re.search(rf"(?:^\s*|제\s*|[\s항])(?<!\d){n}\s*호", tail) or re.search(rf"(?:^|\s){n}\.\s", tail))


def verify(refs: list[LawRef], evidence: dict[str, dict]) -> list[Check]:
    """각 표기를 근거 원문과 대조한다.
    - 법령명이 있으면 근거 원문에서 같은 법령 문맥(조항 앞 150자 안 법령명, 또는 법령명이 없을 때 같은 청크에 그 법령명이
      나오는 경우)이어야 한다. 같은 조 번호가 다른 법령 문맥에서만 나오면 LAW_MISMATCH.
    - 항·호가 있으면 해당 조항 뒤 원문에 '제N항'·원문자(①)·'제N호'·'N.'이 있어야 한다. 없으면 ARTICLE_ONLY."""
    checks = []
    for r in refs:
        occ = _occurrences(evidence, r.article, r.sub)
        if not occ:
            checks.append(Check(r, "NOT_FOUND", note="이번 실행 근거 원문에 해당 조항이 없음"))
            continue
        cand = occ
        if r.law:
            cand = [o for o in occ if o.law == r.law] or [o for o in occ if o.law is None and r.law in o.chunk_laws]
            if not cand:
                other = sorted({o.law for o in occ if o.law})
                checks.append(Check(r, "LAW_MISMATCH", occ[0].chunk_id,
                                    note="근거 원문의 같은 조 번호는 다른 법령 문맥" + (f"({', '.join(other)})" if other else
                                                                              "(법령명 확인 불가)")))
                continue
        ok = [o for o in cand if (r.para is None or _has_para(o.tail, r.para)) and (r.item is None or _has_item(o.tail, r.item))]
        if ok:
            checks.append(Check(r, "VERIFIED", ok[0].chunk_id))
        else:
            checks.append(Check(r, "ARTICLE_ONLY", cand[0].chunk_id, note="조는 근거에서 확인, 항·호는 확인되지 않음"))
    return checks


def unverified(checks: list[Check]) -> list[Check]:
    return [c for c in checks if c.status != "VERIFIED"]


REMOVED = "〔근거 미확인 법령 표기 삭제〕"
DETAIL_REMOVED = "〔항·호 미확인 삭제〕"


def sanitize(text: str, checks: list[Check]) -> tuple[str, list[dict]]:
    """부가 서술(보고서 본문)의 미확인 표기를 지운다. 주장 문장은 남기고 확인되지 않은 법령 근거 표기만 지운다.
    조는 확인됐지만 항·호가 확인되지 않으면(ARTICLE_ONLY) 확인된 조까지만 남긴다. 지운 목록을 돌려준다."""
    out = text
    removed = []
    for c in sorted(unverified(checks), key=lambda c: -c.ref.start):
        r = c.ref
        repl = (text[r.start:r.art_end] + DETAIL_REMOVED) if c.status == "ARTICLE_ONLY" else REMOVED
        out = out[: r.start] + repl + out[r.end:]
        removed.append({"reference": r.label, "status": c.status, "note": c.note})
    return out, list(reversed(removed))


def sanitize_until_clean(text: str, evidence: dict[str, dict]) -> tuple[str, list[dict]]:
    """삭제 → 재검증을 남은 미확인 표기가 없을 때까지 반복한다.
    한 번 지우면 뒤 표기가 이어받는 법령이 바뀌어(예: '규칙 제42조, 법 제999조, 제38조'에서 가운데를 지우면 제38조가
    규칙을 이어받음) 새 미확인이 생길 수 있다. 매 회 표기가 하나 이상 줄고 삭제 표시는 표기를 만들지 않으므로 끝난다."""
    removed_all: list[dict] = []
    for _ in range(len(extract(text)) + 1):
        checks = verify(extract(text), evidence)
        if not unverified(checks):
            break
        text, removed = sanitize(text, checks)
        removed_all += removed
    return text, removed_all


def summary(checks: list[Check]) -> dict:
    return {"total": len(checks), "verified": sum(c.status == "VERIFIED" for c in checks),
            "unverified": [{"reference": c.ref.label, "status": c.status, "note": c.note} for c in unverified(checks)],
            "law_unspecified": sum(1 for c in checks if c.ref.law is None)}
