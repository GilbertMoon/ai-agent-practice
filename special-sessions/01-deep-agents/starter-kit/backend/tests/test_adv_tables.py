"""(심화·선택) 표 추출·검증·행 청크 시험. pdfplumber가 없으면 전체를 건너뛴다(기본 실습에는 필요 없음).

합성 PDF(tests/adv_pdf.py)로 추출 경로를, 칸 격자(TableRecord)로 검증기·청크를 시험한다.
원문 PDF가 있으면(SS01_ADV_TEST_CORPUS 또는 data/corpus/pdf) 실제 쪽도 확인하고, 없으면 그 시험만 건너뛴다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("pdfplumber")

from app.indexing import tables as T  # noqa: E402
from tests import adv_pdf  # noqa: E402

DOC = "D97"


def _pdf(tmp_path: Path, pages, name="t.pdf", images=None) -> Path:
    p = tmp_path / name
    p.write_bytes(adv_pdf.make_pdf(pages, images))
    return p


def _rec(grid, spans=None, **kw) -> T.TableRecord:
    rec = T.TableRecord(DOC, kw.pop("page", 1), kw.pop("table_no", 1), grid, spans=spans or [], **kw)
    return T.structure(rec)


SIMPLE = [["Item", "Height (cm)", "Note"],
          ["Top rail", "90", ""],
          ["Mid rail", "45", "0"],
          ["Toe board", "10", "see note"]]


def test_missing_pdfplumber_gives_clear_korean_message(monkeypatch, tmp_path, capsys):
    import sys
    monkeypatch.setitem(sys.modules, "pdfplumber", None)                  # 설치 안 된 상태 흉내
    with pytest.raises(T.AdvancedDependencyError, match="requirements-advanced.txt"):
        T.extract_document(tmp_path / "x.pdf", DOC)
    from app.cli import extras
    monkeypatch.setattr(extras, "_docs", lambda ids, corpus_dir: [({"document_id": DOC, "source_url": ""},
                                                                   Path(__file__))])
    assert extras.main(["tables", "--ids", DOC, "--dry-run"]) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1].startswith("EXTRAS: FAIL — pdfplumber가 설치되어 있지 않습니다")


# ---------------------------------------------------------------- 추출(합성 PDF)
def test_simple_table_extracts_validates_and_chunks(tmp_path):
    ops = [adv_pdf.text(60, 60, "Body paragraph about guardrails before the table."),
           adv_pdf.text(60, 100, "Table 1 Guardrail dimensions")]
    ops += adv_pdf.table(60, 120, [150, 120, 150], 20, SIMPLE)
    ops.append(adv_pdf.text(60, 230, "Body paragraph after the table."))
    pages = T.extract_document(_pdf(tmp_path, [ops]), DOC, "https://example.org/src")
    assert len(pages) == 1 and pages[0].error is None
    [t] = pages[0].tables
    assert t.verdict == T.PASS, t.reasons
    assert t.columns == ["Item", "Height (cm)", "Note"]
    assert t.units == {"Height (cm)": "cm"}
    assert t.title == "Table 1 Guardrail dimensions" and t.title_source == "caption_above"
    assert t.source_url == "https://example.org/src" and t.bbox
    chunks = T.table_chunks(t)
    assert [c.chunk_id for c in chunks] == ["D97-p001-t01r01", "D97-p001-t01r02", "D97-p001-t01r03"]
    assert [c.ordinal for c in chunks] == [1101, 1102, 1103]
    assert all(c.page == 1 and c.document_id == DOC and len(c.content_hash) == 64 for c in chunks)
    assert chunks[0].text.startswith("[표] Table 1 Guardrail dimensions | 열: Item, Height (cm), Note | 행: Top rail |")
    # 빈칸("")과 0은 다르게 남는다. 값을 지어내지 않는다.
    assert "Note=(빈칸)" in chunks[0].text and "Note=0" in chunks[1].text
    # 본문 텍스트에서는 PASS 표 영역의 글자가 빠진다(두 번 색인되지 않음)
    body = pages[0].body_text
    assert "Body paragraph about guardrails" in body and "after the table" in body
    assert "Top rail" not in body and "Toe board" not in body


def test_body_text_page_without_tables(tmp_path):
    ops = [adv_pdf.text(60, 80, "Only body text on this page."), adv_pdf.text(60, 100, "Second line of text.")]
    [page] = T.extract_document(_pdf(tmp_path, [ops]), DOC)
    assert page.tables == [] and page.error is None
    assert "Only body text on this page." in page.body_text and "Second line" in page.body_text


def test_extraction_failure_is_recorded_not_raised(tmp_path):
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"%PDF-1.4\nthis is not a real pdf")
    res = T.extract_document(bad, DOC)
    assert len(res) == 1 and res[0].tables == [] and res[0].error.startswith("PDF 열기 실패")


def test_merged_header_and_row_label_from_pdf(tmp_path):
    cells = [["Group", "Check item", None, "Result"],
             ["Ladder", "Anti-tip", "Outrigger", ""],
             [None, None, "Tie to structure", ""],
             [None, "Max height 3.5 m", None, ""],
             ["Roof", "Skylight cover", None, ""]]
    merges = [(0, 1, 1, 2), (1, 0, 3, 1), (1, 1, 2, 1), (3, 1, 1, 2), (4, 1, 1, 2)]
    ops = adv_pdf.table(60, 100, [90, 110, 120, 80], 20, cells, merges)
    [page] = T.extract_document(_pdf(tmp_path, [ops]), DOC)
    [t] = page.tables
    assert t.verdict == T.PASS, t.reasons
    assert t.columns == ["Group", "Check item", "Check item", "Result"]
    assert any(s.rowspan == 3 and s.col == 0 for s in t.spans)          # 세로 병합(구분 열)
    assert any(s.colspan == 2 and s.row == 0 for s in t.spans)          # 가로 병합(머리글)
    rows = {r.row_no: r for r in t.rows}
    assert rows[2].label == "Ladder" and rows[2].carried[0]            # 병합된 행 이름을 이어받음
    texts = [c.text for c in T.table_chunks(t)]
    assert "Check item=Anti-tip > Outrigger" in texts[0]               # 같은 머리글 아래 하위 칸
    assert "Group=Ladder; Check item=Anti-tip > Tie to structure" in texts[1]
    assert "Check item=Max height 3.5 m;" in texts[2]


def _two_page(tmp_path, repeat_header: bool):
    head = ["No", "Site", "Amount"]
    p1 = [adv_pdf.text(60, 560, "Table 2 Accident cases")]
    p1 += adv_pdf.table(60, 580, [60, 120, 120], 22, [head] + [[str(i), f"Site {i}", f"{i}0 m"] for i in range(1, 10)])
    rows2 = [[str(i), f"Site {i}", f"{i}0 m"] for i in range(10, 13)]
    p2 = adv_pdf.table(60, 60, [60, 120, 120], 22, ([head] if repeat_header else []) + rows2)
    return T.extract_document(_pdf(tmp_path, [p1, p2]), DOC)


def test_multipage_table_with_repeated_header_is_linked(tmp_path):
    pages = _two_page(tmp_path, repeat_header=True)
    t1, t2 = pages[0].tables[0], pages[1].tables[0]
    assert t1.bbox[3] > 842 * 0.8 and t2.bbox[1] < 842 * 0.2
    assert t2.continuation_of == t1.table_id and t2.header_repeated
    assert t2.verdict == T.PASS and t2.title == "Table 2 Accident cases" and t2.title_source == "continued"
    assert [r.label for r in t2.rows] == ["10 Site 10", "11 Site 11", "12 Site 12"]
    assert T.table_chunks(t2)[0].chunk_id == "D97-p002-t01r01"


def test_multipage_table_without_header_goes_to_review(tmp_path):
    pages = _two_page(tmp_path, repeat_header=False)
    t2 = pages[1].tables[0]
    assert t2.verdict == T.REVIEW
    assert any("쪽 넘김 이어짐" in r or "머리글에 숫자" in r for r in t2.reasons)
    assert T.table_chunks(t2) == []
    assert "Site 11" in pages[1].body_text                               # 색인 제외 표의 글자는 본문에 남는다


# ---------------------------------------------------------------- 검증기·청크(칸 격자)
def test_multilevel_header_with_explicit_spans():
    grid = [["구분", "치수", None, "비고"],
            [None, "높이(cm)", "폭(cm)", None],
            ["상부 난간대", "90", "", "이상"],
            ["중간 난간대", "45", "0", ""]]
    spans = [T.Span(0, 0, 2, 1), T.Span(0, 1, 1, 2), T.Span(0, 3, 2, 1), T.Span(1, 1), T.Span(1, 2)]
    spans += [T.Span(r, c) for r in (2, 3) for c in range(4)]
    t = _rec(grid, spans)
    assert len(t.header_rows) == 2
    assert t.columns == ["구분", "치수 / 높이(cm)", "치수 / 폭(cm)", "비고"]
    assert t.units == {"치수 / 높이(cm)": "cm", "치수 / 폭(cm)": "cm"}
    assert T.validate(t) == (T.PASS, [])
    text = T.table_chunks(t)[1].text
    assert "치수 / 폭(cm)=0" in text and "비고=(빈칸)" in text and "행: 중간 난간대" in text


def test_blank_and_zero_are_distinct():
    t = _rec([r[:] for r in SIMPLE])
    T.validate(t)
    a, b = T.table_chunks(t)[:2]
    assert "Note=(빈칸)" in a.text and "Note=0" not in a.text
    assert "Note=0" in b.text and "(빈칸)" not in b.text


def test_shifted_column_goes_to_review_and_is_not_indexed():
    grid = [["Item", "Height (cm)", "Note"],
            ["A", "90", "ok"], ["B", "45", "ok"], ["C", "10", "ok"],
            ["D", "fixed", "20"]]                                       # 값이 한 칸씩 밀림
    t = _rec(grid)
    verdict, reasons = T.validate(t)
    assert verdict == T.REVIEW
    assert any("행 밀림 의심" in r and "4행" in r for r in reasons)
    assert T.table_chunks(t) == []


def test_row_width_mismatch_goes_to_review():
    t = _rec([["Item", "Height (cm)", "Note"], ["A", "90", "x"], ["B", "45", "y", "extra"]])
    verdict, reasons = T.validate(t)
    assert verdict == T.REVIEW and any("열 수 불일치" in r for r in reasons)


def test_missing_required_unit_goes_to_review_and_is_configurable():
    grid = [["Item", "Height", "Note"], ["A", "90", "x"], ["B", "45", "y"]]
    t = _rec(grid)
    verdict, reasons = T.validate(t)
    assert verdict == T.REVIEW and any("단위 누락" in r and "Height" in r for r in reasons)
    assert T.table_chunks(t) == []
    # 표 제목의 '단위: cm'가 있으면 통과
    t2 = _rec([r[:] for r in grid], caption_above="표 3 난간 치수 (단위: cm)")
    assert T.validate(t2)[0] == T.PASS and t2.table_unit == "cm"
    assert "단위: cm" in T.table_chunks(t2)[0].text
    # 표 종류별 설정: 숫자 열 단위 검사를 끄면 통과
    cfg = T.ValidationConfig(require_unit_for_numeric=False, unit_required_keywords=())
    assert T.validate(_rec([r[:] for r in grid]), cfg)[0] == T.PASS
    # 숫자 열 일반 규칙을 꺼도 키워드 열(높이 등)은 단위가 필수
    t3 = _rec([["항목", "높이", "비고"], ["A", "90", "x"], ["B", "45", "y"]])
    assert T.validate(t3, T.ValidationConfig(require_unit_for_numeric=False))[0] == T.REVIEW


def test_index_column_needs_no_unit():
    t = _rec([["연번", "지역", "금액"], ["1", "대구", "1~50억"], ["2", "김천", "120억 이상"], ["3", "성남", "1억 미만"]])
    assert T.validate(t) == (T.PASS, [])
    assert T.table_chunks(t)[1].text.endswith("연번=2; 지역=김천; 금액=120억 이상")
    assert "행: 2 김천" in T.table_chunks(t)[1].text


def test_empty_and_layout_tables_fail():
    assert T.validate(_rec([["A", "B"], ["", ""]]))[0] == T.FAIL
    assert T.validate(_rec([["Header only", "X"]]))[0] == T.FAIL
    v, reasons = T.validate(_rec([[""], ["사진 설명"]]))
    assert v == T.FAIL and any("열이 1개" in r for r in reasons)
    v, reasons = T.validate(_rec([["a", "b"], ["c", "d"]], bbox=(10, 10, 30, 20)))
    assert v == T.FAIL and any("너무 작음" in r for r in reasons)


def test_cells_are_redacted():
    t = _rec([["담당", "연락처"], ["김OO", "010-1234-5678"]])
    t.grid = [[T.clean_cell(v, t.pii_hits) for v in row] for row in t.grid]
    T.structure(t)
    T.validate(t, T.ValidationConfig(require_unit_for_numeric=False))
    assert "[전화번호]" in T.table_chunks(t)[0].text and "1234" not in T.table_chunks(t)[0].text
    assert t.pii_hits == {"mobile": 1}


def test_long_row_is_split_keeping_row_id_and_headers():
    long_text = "가" * 1500
    t = _rec([["항목", "설명"], ["긴 행", long_text]])
    T.validate(t, T.ValidationConfig(max_header_chars=40))
    chunks = T.table_chunks(t)
    assert len(chunks) >= 2
    assert [c.chunk_id for c in chunks][:2] == ["D97-p001-t01r01s1", "D97-p001-t01r01s2"]
    assert all(c.text.startswith("[표] (제목 없음) | 열: 항목, 설명 | 행: 긴 행") for c in chunks)
    assert all(len(c.text) <= T.ROW_CHAR_BUDGET + 20 for c in chunks)
    assert sum(c.text.count("가") for c in chunks) == 1500                # 내용 손실 없음
    import re
    assert all(re.fullmatch(r"[A-Za-z0-9_\-]+", c.chunk_id) for c in chunks)


def test_review_queue_file(tmp_path):
    ok = _rec([r[:] for r in SIMPLE])
    bad = _rec([["Item", "Height", "Note"], ["A", "90", "x"], ["B", "45", "y"]], table_no=2)
    T.validate(ok)
    T.validate(bad)
    p = T.write_review_queue([ok, bad], tmp_path / "q.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    by_id = {x["table_id"]: x for x in data["tables"]}
    assert by_id["D97-p001-t02"]["verdict"] == T.REVIEW and by_id["D97-p001-t02"]["reasons"]
    assert [x["table_id"] for x in T.review_queue([ok, bad])] == ["D97-p001-t02"]


# ---------------------------------------------------------------- CLI(저장 없이) + DB 저장
def _fake_docs(path: Path):
    doc = {"document_id": DOC, "title": "시험용 합성 표", "publisher": "TEST", "category": "test",
           "source_url": "https://example.org/d97", "filename": path.name}
    return lambda ids, corpus_dir: [(doc, path)]


def test_cli_tables_dry_run_writes_review_file(tmp_path, monkeypatch):
    from app.cli import extras
    ops = adv_pdf.table(60, 120, [150, 120, 150], 20, SIMPLE)
    ops += adv_pdf.table(60, 300, [150, 120, 150], 20, [["Item", "Height", "Note"], ["A", "90", "x"], ["B", "45", "y"]])
    pdf = _pdf(tmp_path, [ops])
    monkeypatch.setattr(extras, "_docs", _fake_docs(pdf))
    monkeypatch.setattr(extras, "OUT", tmp_path / "out")
    r = extras.run_tables([DOC], dry_run=True)
    assert r["counts"] == {"PASS": 1, "REVIEW_PENDING": 1, "FAIL": 0} and r["chunks"] == 3 and r["stored"] == {}
    q = json.loads((tmp_path / "out" / "tables_review.json").read_text(encoding="utf-8"))
    assert {x["verdict"] for x in q["tables"]} == {"PASS", "REVIEW_PENDING"}


@pytest.fixture()
def d97_cleanup():
    from app import db

    def wipe():
        db.execute("DELETE FROM chunks WHERE document_id='D97'")
        db.execute("DELETE FROM documents WHERE document_id='D97'")
    wipe()
    yield
    wipe()


def test_store_pass_table_chunks_without_touching_body(tmp_path, monkeypatch, d97_cleanup):
    from app import db
    from app.cli import extras
    from tests.helpers import FakeEmbedder
    pdf = _pdf(tmp_path, [adv_pdf.table(60, 120, [150, 120, 150], 20, SIMPLE)])
    monkeypatch.setattr(extras, "_docs", _fake_docs(pdf))
    monkeypatch.setattr(extras, "OUT", tmp_path / "out")
    emb = FakeEmbedder()
    r = extras.run_tables([DOC], dry_run=False, embedder=emb)
    assert r["stored"][DOC]["stored"] == 3
    # 본문 청크가 있어도 표 저장은 건드리지 않는다
    db.execute("""INSERT INTO chunks (chunk_id, document_id, page, ordinal, content, content_hash)
                  VALUES ('D97-p001-c00','D97',1,0,'본문','h-body')""")
    rows = db.fetch_all("SELECT chunk_id, ordinal, embedding_model FROM chunks WHERE document_id='D97' ORDER BY chunk_id")
    assert [x["chunk_id"] for x in rows] == ["D97-p001-c00", "D97-p001-t01r01", "D97-p001-t01r02", "D97-p001-t01r03"]
    # 다시 실행 → 임베딩 0(멱등)
    r2 = extras.run_tables([DOC], dry_run=False, embedder=emb)
    assert r2["stored"][DOC] == {"stored": 0, "skipped_existing": 3, "deleted": 0, "retired": 0}
    # 표가 바뀌어 행이 줄면 사라진 표 청크만 지운다(본문 청크 유지)
    pdf.write_bytes(adv_pdf.make_pdf([adv_pdf.table(60, 120, [150, 120, 150], 20, SIMPLE[:3])]))
    r3 = extras.run_tables([DOC], dry_run=False, embedder=emb)
    assert r3["stored"][DOC]["deleted"] == 1
    ids = [x["chunk_id"] for x in db.fetch_all("SELECT chunk_id FROM chunks WHERE document_id='D97' ORDER BY chunk_id")]
    assert ids == ["D97-p001-c00", "D97-p001-t01r01", "D97-p001-t01r02"]
    # 표가 검토 대기(REVIEW_PENDING)로 바뀌면 그 표의 청크는 색인에서 빠진다
    pdf.write_bytes(adv_pdf.make_pdf([adv_pdf.table(60, 120, [150, 120, 150], 20,
                                                    [["Item", "Height", "Note"], ["A", "90", "x"], ["B", "45", "y"]])]))
    r4 = extras.run_tables([DOC], dry_run=False, embedder=emb)
    assert r4["counts"]["REVIEW_PENDING"] == 1 and r4["stored"][DOC]["deleted"] == 2
    ids = [x["chunk_id"] for x in db.fetch_all("SELECT chunk_id FROM chunks WHERE document_id='D97'")]
    assert ids == ["D97-p001-c00"]


# ---------------------------------------------------------------- 실제 원문 쪽(있을 때만)
def _corpus() -> Path:
    from app.config import get_settings
    return Path(os.environ.get("SS01_ADV_TEST_CORPUS") or get_settings().corpus_dir)


def _real(doc: str) -> Path:
    from app.indexing.corpus import load_manifest, sha256
    p = _corpus() / f"{doc}.pdf"
    if not p.exists():
        pytest.skip(f"원문 {doc}.pdf 없음(SS01_ADV_TEST_CORPUS 또는 data/corpus/pdf)")
    d = next(x for x in load_manifest()["documents"] if x["document_id"] == doc)
    if d.get("sha256") and sha256(p) != d["sha256"]:
        pytest.skip(f"{doc}.pdf sha256이 manifest와 다름")
    return p


def test_real_d08_accident_table_two_pages():
    pages = T.extract_document(_real("D08"), "D08")
    t1, t2 = pages[0].tables[0], pages[1].tables[0]
    assert (t1.verdict, t2.verdict) == (T.PASS, T.PASS)
    assert t1.columns == ["연번", "지역", "재해개요", "공사금액", "기인물 (재해유형)", "비고"]
    assert len(t1.rows) == 9 and len(t2.rows) == 8 and t2.continuation_of == t1.table_id
    r2 = T.table_chunks(t1)[1]
    assert r2.chunk_id == "D08-p001-t01r02" and "행: 2 김천" in r2.text
    assert "공사금액=1~50억" in r2.text and "5.5m" in r2.text and "비고=(빈칸)" in r2.text
    assert "김천" not in pages[0].body_text                                # 표 글자는 본문에서 빠짐


def test_real_d15_checklist_merged_rows_and_form_table():
    pages = T.extract_document(_real("D15"), "D15")
    form, check = pages[0].tables[0], pages[1].tables[0]
    assert form.verdict == T.REVIEW                                      # 사업장 개요 입력 양식
    assert check.verdict == T.PASS and check.title == "3. 추락사고 위험 중점사항"
    texts = [c.text for c in T.table_chunks(check)]
    hit = [t for t in texts if "3.5미터 초과" in t]
    assert len(hit) == 1 and "구분=사다리작업 시의 추락방지" in hit[0] and "점검결과=(빈칸)" in hit[0]


def test_real_d12_photo_frames_are_not_tables():
    pages = T.extract_document(_real("D12"), "D12")
    tabs = [t for p in pages for t in p.tables]
    assert tabs and all(t.verdict == T.FAIL for t in tabs)
    assert all(T.table_chunks(t) == [] for t in tabs)
