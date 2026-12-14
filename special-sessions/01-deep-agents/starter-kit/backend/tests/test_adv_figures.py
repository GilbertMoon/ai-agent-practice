"""(심화·선택) 그림 추출·캡션 연결·설명 검토·색인 시험. pdfplumber가 없으면 건너뛴다.

Vision API는 실제로 부르지 않는다(httpx.MockTransport / 가짜 제공자).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytest.importorskip("pdfplumber")

import httpx  # noqa: E402

from app.indexing import figures as F  # noqa: E402
from tests import adv_pdf  # noqa: E402

DOC = "D98"


def _fig(**kw) -> F.FigureRecord:
    base = dict(document_id=DOC, page=1, figure_no=1, bbox=(100, 100, 300, 250), image_sha256="ab" * 32)
    base.update(kw)
    return F.FigureRecord(**base)


# ---------------------------------------------------------------- 캡션 연결(규칙)
BOX = (100.0, 100.0, 300.0, 250.0)


def test_caption_prefix_link():
    lines = [F.Line(110, 256, 260, 266, "그림 1 안전난간 설치 예"), F.Line(60, 300, 500, 310, "본문 문단입니다.")]
    cap, status, method, conf, cands, note = F.link_caption(BOX, lines)
    assert (cap, status, method) == ("그림 1 안전난간 설치 예", F.LINKED, "prefix") and conf == 0.9


def test_caption_label_below_link():
    lines = [F.Line(150, 254, 230, 264, "작업발판(작업대)")]
    cap, status, method, conf, *_ = F.link_caption(BOX, lines)
    assert (cap, status, method, conf) == ("작업발판(작업대)", F.LINKED, "label_below", 0.6)


def test_ambiguous_caption_needs_review_and_is_not_guessed():
    lines = [F.Line(110, 80, 260, 90, "[그림 2] 위쪽 후보"), F.Line(110, 256, 260, 266, "<그림 3> 아래쪽 후보")]
    cap, status, method, conf, cands, note = F.link_caption(BOX, lines)
    assert cap is None and status == F.NEEDS_REVIEW and method is None and len(cands) == 2
    # 라벨 한 줄이 두 그림 아래에 함께 걸침 → 애매
    other = (100.0, 100.0, 300.0, 248.0)
    lines = [F.Line(150, 254, 230, 264, "공용 라벨")]
    cap, status, *_ = F.link_caption(BOX, lines, [BOX, other])
    assert cap is None and status == F.NEEDS_REVIEW
    # 후보 없음
    cap, status, *_rest = F.link_caption(BOX, [F.Line(60, 400, 500, 410, "멀리 떨어진 본문")])
    assert cap is None and status == F.NEEDS_REVIEW and _rest[-1] == "캡션 후보 없음"


# ---------------------------------------------------------------- 추출(합성 PDF)
def _pdf(tmp_path: Path, pages, images) -> Path:
    p = tmp_path / "f.pdf"
    p.write_bytes(adv_pdf.make_pdf(pages, images))
    return p


def test_extract_figures_links_caption_skips_tiny_and_empty_page(tmp_path):
    p1 = [adv_pdf.image("Im1", 100, 100, 200, 150), adv_pdf.text(110, 256, "Figure 1 Guardrail example"),
          adv_pdf.image("Im2", 400, 100, 12, 12)]                             # 장식용 작은 이미지
    p2 = [adv_pdf.text(60, 80, "Page without any image.")]
    path = _pdf(tmp_path, [p1, p2], {"Im1": adv_pdf.rgb(1), "Im2": adv_pdf.rgb(2)})
    figs, info = F.extract_figures(path, DOC, "https://example.org/f")
    assert info == [{"page": 1, "figures": 1, "skipped_small": 1}, {"page": 2, "figures": 0, "skipped_small": 0}]
    [f] = figs
    assert f.figure_id == "D98-p001-f01" and f.caption == "Figure 1 Guardrail example"
    assert f.caption_status == F.LINKED and f.link_method == "prefix" and f.source_url == "https://example.org/f"
    assert len(f.image_sha256) == 64 and abs(f.bbox[0] - 100) < 1 and abs(f.bbox[1] - 100) < 1
    assert f.ai_description is None and f.validation_status == F.UNVERIFIED
    assert [c.text for c in F.figure_chunks(figs, "caption")] == ["[그림] Figure 1 Guardrail example"]


def test_extract_figures_no_caption_is_not_indexed(tmp_path):
    path = _pdf(tmp_path, [[adv_pdf.image("Im1", 100, 100, 200, 150), adv_pdf.text(60, 500, "far away text")]],
                {"Im1": adv_pdf.rgb(3)})
    figs, _ = F.extract_figures(path, DOC)
    assert figs[0].caption is None and figs[0].caption_status == F.NEEDS_REVIEW
    assert F.figure_chunks(figs, "caption") == [] and F.figure_chunks(figs, "vision") == []


# ---------------------------------------------------------------- 설명·검토·색인
def test_caption_only_vs_caption_plus_verified_description():
    f = _fig(caption="작업발판(작업대)", caption_status=F.LINKED, ai_description="길이 185㎝ 표시가 있다.",
             description_model=F.FIXTURE_MODEL_LABEL, description_source="fixture", validation_status=F.VERIFIED)
    [cap] = F.figure_chunks([f], "caption")
    [vis] = F.figure_chunks([f], "vision")
    assert cap.text == "[그림] 작업발판(작업대)"
    assert vis.text == "[그림] 작업발판(작업대) | 설명(AI 생성·검토됨): 길이 185㎝ 표시가 있다."
    assert cap.chunk_id == vis.chunk_id == "D98-p001-f01" and vis.ordinal == 2001
    assert cap.content_hash != vis.content_hash and F.is_ai_text(vis.text) and not F.is_ai_text(cap.text)


def test_unverified_or_rejected_description_is_excluded():
    for status in (F.UNVERIFIED, F.REJECTED):
        f = _fig(caption="그림 캡션", caption_status=F.LINKED, ai_description="검토 전 설명", validation_status=status)
        [c] = F.figure_chunks([f], "vision")
        assert c.text == "[그림] 그림 캡션" and "검토 전 설명" not in c.text


def test_fixture_provider_matches_by_doc_page_and_hash(tmp_path):
    fx = tmp_path / "d.json"
    fx.write_text(json.dumps({"descriptions": [
        {"document_id": DOC, "page": 1, "image_sha256": "ab" * 32, "description": "보이는 것만 쓴 설명",
         "validation_status": "VERIFIED", "verified_by": "검토자"}]}, ensure_ascii=False), encoding="utf-8")
    prov = F.FixtureDescriptionProvider(fx)
    f, other = _fig(), _fig(image_sha256="cd" * 32)
    assert prov.apply(f) and not prov.apply(other)
    assert f.description_source == "fixture" and f.validation_status == F.VERIFIED and f.verified_by == "검토자"
    assert f.description_model == F.FIXTURE_MODEL_LABEL
    assert other.ai_description is None


def test_shipped_fixture_is_labelled_and_not_vision():
    data = json.loads((Path(__file__).resolve().parents[2] / "data" / "fixtures" / "figures" / "descriptions.json")
                      .read_text(encoding="utf-8"))
    items = data["descriptions"]
    assert 2 <= sum(d["validation_status"] == "VERIFIED" for d in items) <= 4
    assert all("실제 Vision API 아님" in d["description_model"] for d in items)
    assert all(len(d["image_sha256"]) == 64 for d in items)


def _ok_transport(content="그림 설명 초안"):
    def handler(request: httpx.Request):
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    return httpx.MockTransport(handler)


def test_vision_provider_success_stays_unverified_and_unindexed():
    prov = F.OpenAIVisionProvider("test-key", "test-model", transport=_ok_transport("연락처 010-1234-5678 표시"))
    f = _fig(caption="캡션", caption_status=F.LINKED)
    assert prov.apply(f, b"\x89PNG fake")
    assert f.description_source == "vision_api" and f.description_model == "test-model"
    assert f.validation_status == F.UNVERIFIED and "[전화번호]" in f.ai_description
    assert F.figure_chunks([f], "vision")[0].text == "[그림] 캡션"


def test_vision_provider_failure_leaves_no_description():
    prov = F.OpenAIVisionProvider("test-key", "m", transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    f = _fig(caption="캡션", caption_status=F.LINKED)
    assert not prov.apply(f, b"png")
    assert f.ai_description is None and f.description_source is None and "Vision 호출 실패" in f.review_notes
    assert F.figure_chunks([f], "vision")[0].text == "[그림] 캡션"

    def boom(request):
        raise httpx.ConnectError("no network")
    prov2 = F.OpenAIVisionProvider("test-key", "m", transport=httpx.MockTransport(boom))
    assert not prov2.apply(f, b"png") and f.ai_description is None


def test_vision_provider_refuses_without_key():
    with pytest.raises(F.VisionUnavailable):
        F.OpenAIVisionProvider("", "model")
    with pytest.raises(F.VisionUnavailable):
        F.OpenAIVisionProvider(None, "model")


# ---------------------------------------------------------------- CLI
def _fake_docs(path: Path):
    doc = {"document_id": DOC, "title": "시험용 합성 그림", "publisher": "TEST", "category": "test",
           "source_url": "https://example.org/d98", "filename": path.name}
    return lambda ids, corpus_dir: [(doc, path)]


def test_cli_default_never_builds_vision_provider(tmp_path, monkeypatch, capsys):
    from app.cli import extras
    path = _pdf(tmp_path, [[adv_pdf.image("Im1", 100, 100, 200, 150), adv_pdf.text(110, 256, "Figure 1 A")]],
                {"Im1": adv_pdf.rgb(4)})
    monkeypatch.setattr(extras, "_docs", _fake_docs(path))
    monkeypatch.setattr(extras, "OUT", tmp_path / "out")

    def forbidden(*a, **k):
        raise AssertionError("기본 실행에서 Vision 제공자를 만들면 안 된다")
    monkeypatch.setattr(F, "OpenAIVisionProvider", forbidden)
    assert extras.cmd_figures([DOC], "vision", False, True) == 0
    assert "EXTRAS: PASS" in capsys.readouterr().out.strip().splitlines()[-1]
    data = json.loads((tmp_path / "out" / "figures_review.json").read_text(encoding="utf-8"))
    assert data["figures"][0]["figure_id"] == "D98-p001-f01"


def test_cli_vision_api_refuses_without_key(tmp_path, monkeypatch, capsys):
    from app.cli import extras
    monkeypatch.setattr(extras, "OUT", tmp_path / "out")
    assert extras.cmd_figures([DOC], "vision", True, True) == 1          # 시험 환경은 OPENAI_API_KEY가 비어 있다
    out = capsys.readouterr().out
    assert "비용" in out and "EXTRAS: FAIL" in out and "OPENAI_API_KEY" in out


def test_run_figures_with_failing_vision_provider(tmp_path, monkeypatch):
    from app.cli import extras
    path = _pdf(tmp_path, [[adv_pdf.image("Im1", 100, 100, 200, 150), adv_pdf.text(110, 256, "Figure 1 A")]],
                {"Im1": adv_pdf.rgb(5)})
    monkeypatch.setattr(extras, "_docs", _fake_docs(path))
    monkeypatch.setattr(extras, "OUT", tmp_path / "out")

    class Failing:
        def apply(self, fig, png):
            assert png[:4] == b"\x89PNG"                                  # 그림 영역을 PNG로 렌더링해 넘긴다
            fig.review_notes = "Vision 호출 실패: TimeoutException"
            return False
    r = extras.run_figures([DOC], "vision", True, True, vision_provider=Failing(),
                           fixture_path=tmp_path / "none.json")
    assert r["vision_calls"] == 1 and r["vision_failures"] == 1 and r["chunks"] == 1
    assert r["figures"][0]["ai_description"] is None and r.get("ai_chunks", 0) == 0


# ---------------------------------------------------------------- 실제 원문 그림(있을 때만)
def _real(doc: str) -> Path:
    from app.config import get_settings
    p = Path(os.environ.get("SS01_ADV_TEST_CORPUS") or get_settings().corpus_dir) / f"{doc}.pdf"
    if not p.exists():
        pytest.skip(f"원문 {doc}.pdf 없음")
    return p


def test_real_d13_fixture_description_links_to_figure():
    from app.cli.extras import FIXTURE
    figs, _ = F.extract_figures(_real("D13"), "D13", pages=[2])
    prov = F.FixtureDescriptionProvider(FIXTURE)
    for f in figs:
        prov.apply(f)
    by_id = {f.figure_id: f for f in figs}
    f1, f2 = by_id["D13-p002-f01"], by_id["D13-p002-f02"]
    assert f1.caption == "작업발판(작업대)" and f1.validation_status == F.VERIFIED
    assert "185㎝" in F.figure_chunks([f1], "vision")[0].text
    assert f2.validation_status == F.UNVERIFIED and F.figure_chunks([f2], "vision")[0].text == "[그림] 통로용 작업발판"


def test_real_d12_verified_description_without_caption_is_not_indexed():
    from app.cli.extras import FIXTURE
    figs, _ = F.extract_figures(_real("D12"), "D12", pages=[3])
    prov = F.FixtureDescriptionProvider(FIXTURE)
    f = next(x for x in figs if x.figure_no == 1)
    assert prov.apply(f) and f.validation_status == F.VERIFIED
    assert f.caption_status == F.NEEDS_REVIEW and F.figure_chunks([f], "vision") == []
