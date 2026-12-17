"""점검 실행기 테스트: 맞는 파일은 통과시키고, 망가진 파일은 해당 STEP에서 잡아야 한다."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_ch06 as C  # noqa: E402

CODE = C.SHARED.read_text(encoding="utf-8")


def test_shared_copy_passes_every_check(capsys, tmp_path):
    record = tmp_path / "record.md"
    assert C.main(["--lab", str(C.SHARED), "--record", str(record)]) == 0
    assert f"자동 점검 {len(C.CHECKS)}/{len(C.CHECKS)} PASS" in capsys.readouterr().out
    text = record.read_text(encoding="utf-8")
    assert text.count("| PASS |") == len(C.CHECKS)
    assert text.count("| NOT_RUN |") == len(C.MANUAL)      # 실행하지 않은 항목을 PASS로 적지 않는다
    for expected in ("점검 파일: 공개 사본", "SHA-256", "실행 일시", "langgraph 1."):
        assert expected in text


@pytest.mark.parametrize("old, new, step", [
    ('if "no_reset" in MUTANT:', "if True:", "S09-A"),
    ('"source_history": s["sources"], "trace": ["close_turn:OK"]}', '"trace": ["close_turn:OK"]}', "S10"),
    ('print(node + ": " + ",".join(sorted(update)))', 'print(node + ": " + str(update))', "S11"),
    ('if s["status"] == "ERROR" and "error_to_abstain" not in MUTANT:', "if False:", "S11"),
    ('known = thread in self.owners if "no_owner_check" in MUTANT else', "known = thread in self.owners if True else", "S07"),
    ('if "write_before_review" in MUTANT:', "if True:", "S13"),
    ('if "write_before_review" in MUTANT:', "if True:", "S14"),
    ('if type(decision) is not bool and "truthy_approval" not in MUTANT:', "if type(decision) is not bool:", "S15-B"),
    ('if type(decision) is not bool and "truthy_approval" not in MUTANT:', "if False:", "S15"),
    ('and "no_expiry" not in MUTANT:', "and False:", "S15-A"),
    ('and "no_recheck" not in MUTANT:', "and False:", "S15-A"),
    ('    ("I9", "index",', '    ("X9", "index",', "S15-B"),
])
def test_broken_lab_is_detected(tmp_path, old, new, step):
    assert CODE.count(old) == 1
    lab = tmp_path / "ch06_control_lab.py"
    lab.write_text(CODE.replace(old, new), encoding="utf-8")
    assert [(s, verdict) for s, verdict, _ in C.run_checks(lab, [step])] == [(step, "FAIL")]


def test_error_reason_is_shown(tmp_path):
    lab = tmp_path / "ch06_control_lab.py"
    lab.write_text("import no_such_module_ch06\n", encoding="utf-8")
    for step, verdict, message in C.run_checks(lab, ["S04", "S04-A", "S06", "S13", "S15-B"]):
        assert verdict == "FAIL" and "ModuleNotFoundError" in message, step


def test_every_child_process_has_tracing_off(monkeypatch):
    seen, real = [], C.subprocess.run
    for name in C.TRACING:
        monkeypatch.setenv(name, "true")
    monkeypatch.setattr(C.subprocess, "run", lambda *a, **kw: seen.append(kw["env"]) or real(*a, **kw))
    assert C.run_checks(C.SHARED, ["S03", "S07"])[1][1] == "PASS"
    assert len(seen) == 3 and all(env[name] == "false" for env in seen for name in C.TRACING)


def test_added_matrix_row_is_accepted(tmp_path):
    lab = tmp_path / "ch06_control_lab.py"
    row = '    ("N1", "query", (QUESTIONS[3],), {"status": "ABSTAINED", "code": "NO_EVIDENCE"}),\n'
    assert CODE.count("\nMATRIX = [\n") == 1
    lab.write_text(CODE.replace("\nMATRIX = [\n", "\nMATRIX = [\n" + row), encoding="utf-8")
    assert C.s15b(lab).startswith("매트릭스 21/21 PASS")


def test_existing_record_and_missing_lab_are_refused(tmp_path):
    record = tmp_path / "record.md"
    record.write_text("내 기록", encoding="utf-8")
    for args in (["--lab", str(C.SHARED), "--record", str(record)], ["--lab", str(tmp_path / "none.py")],
                 ["--lab", str(C.SHARED), "--record", str(tmp_path / "no_folder" / "record.md")]):
        with pytest.raises(SystemExit) as exc:
            C.main(args)
        assert exc.value.code == 2
    assert record.read_text(encoding="utf-8") == "내 기록"
