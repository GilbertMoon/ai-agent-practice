"""점검 실행기 테스트: 맞는 파일은 통과시키고, 망가진 파일은 해당 STEP에서 잡아야 한다."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_ch05 as C  # noqa: E402

CODE = C.SHARED.read_text(encoding="utf-8")


def test_shared_copy_passes_every_check(capsys, tmp_path):
    record = tmp_path / "record.md"
    assert C.main(["--lab", str(C.SHARED), "--record", str(record)]) == 0
    assert f"자동 점검 {len(C.CHECKS)}/{len(C.CHECKS)} PASS" in capsys.readouterr().out
    text = record.read_text(encoding="utf-8")
    assert text.count("| PASS |") == len(C.CHECKS)
    assert text.count("| NOT_RUN |") == len(C.MANUAL)      # 실행하지 않은 항목을 PASS로 적지 않는다


@pytest.mark.parametrize("old, new, step", [
    ("trace: Annotated[list, operator.add]   #", "trace: list   #", "S14-A"),
    ('if draft["abstained"] or "no_citation_guard" in MUTANT:', "if True:", "S12-A"),
    ('return {"status": "SKIPPED", "code": "DUPLICATE"', 'return {"status": "FAILED", "code": "DUPLICATE"', "S08-A"),
    ('g.add_edge("generate", "validate")', 'g.add_edge("generate", END)', "S06"),
    ("if not 1 <= value <= 200:", "if True:", "S15-A"),
])
def test_broken_lab_is_detected(tmp_path, old, new, step):
    assert CODE.count(old) == 1
    lab = tmp_path / "ch05_graph_lab.py"
    lab.write_text(CODE.replace(old, new), encoding="utf-8")
    failed = {s for s, verdict, _ in C.run_checks(lab) if verdict == "FAIL"}
    assert step in failed


def test_added_matrix_row_is_accepted(tmp_path):
    lab = tmp_path / "ch05_graph_lab.py"
    row = '    ("N1", "query", ("B동 소화기 수량", 2, "none"), {"status": "ABSTAINED"}),\n'
    lab.write_text(CODE.replace("MATRIX = [\n", "MATRIX = [\n" + row), encoding="utf-8")
    assert C.s14a(lab) == "15/15 PASS"


def test_existing_record_and_missing_lab_are_refused(tmp_path):
    record = tmp_path / "record.md"
    record.write_text("내 기록", encoding="utf-8")
    for args in (["--lab", str(C.SHARED), "--record", str(record)], ["--lab", str(tmp_path / "none.py")]):
        with pytest.raises(SystemExit) as exc:
            C.main(args)
        assert exc.value.code == 2
    assert record.read_text(encoding="utf-8") == "내 기록"
