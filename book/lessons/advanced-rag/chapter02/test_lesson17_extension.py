import unittest
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from lesson17_lab import Answer
from lesson17_extension import offline, validate_sources, EVIDENCE, preflight, live, synthetic_factual_check

class ExtensionTests(unittest.TestCase):
    def test_fixture_answer(self):
        result = offline()
        self.assertEqual((result.answer, result.sources, result.abstained), ("8개", ["FALL-01"], False))

    def test_unknown_source(self):
        with self.assertRaises(ValueError):
            validate_sources(Answer(answer="8개", sources=["UNKNOWN"], abstained=False), EVIDENCE)

    def test_empty_evidence(self):
        self.assertTrue(offline(evidence={}).abstained)

    def test_schema_not_truth(self):
        result = validate_sources(Answer(answer="99개", sources=["FALL-01"], abstained=False), EVIDENCE)
        self.assertNotEqual(result.answer, "8개")

    def test_changed_evidence_id(self):
        self.assertEqual(offline(evidence={"FALL-02": "합성 수량 8개"}).sources, ["FALL-02"])

    def test_preflight_process_precedence_and_no_key_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("OPENAI_API_KEY=file-secret\nCHAT_MODEL=test-model\nLANGSMITH_TRACING=false\n", encoding="utf-8")
            with patch.dict(os.environ, {"OPENAI_API_KEY": "process-secret"}, clear=True):
                with redirect_stdout(StringIO()) as out:
                    self.assertTrue(preflight(path))
                self.assertEqual(os.environ["OPENAI_API_KEY"], "process-secret")
                self.assertNotIn("process-secret", out.getvalue())
                self.assertNotIn("file-secret", out.getvalue())

    def test_tracing_requires_key(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fake", "CHAT_MODEL": "test", "LANGSMITH_TRACING": "true"}, clear=True):
            with redirect_stdout(StringIO()):
                self.assertFalse(preflight())

    def test_reject_unapproved_endpoint(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fake", "CHAT_MODEL": "test", "LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "fake", "LANGSMITH_ENDPOINT": "https://example.invalid"}, clear=True):
            with redirect_stdout(StringIO()):
                self.assertFalse(preflight())

    def test_live_requires_approval(self):
        with patch("lesson17_extension.preflight") as check:
            with redirect_stdout(StringIO()):
                self.assertEqual(live(), 2)
            check.assert_not_called()

    def test_quantity_valid_variants(self):
        for text in ("8개", "8개입니다.", "안전대 실제 수량은 8개입니다.",
                     "안전대의 실제 수량은 8 개이다.", "안전대는 8개입니다.", " 8개 "):
            with self.subTest(text=text):
                self.assertTrue(synthetic_factual_check(
                    Answer(answer=text, sources=["FALL-01"], abstained=False)))

    def test_quantity_invalid_variants(self):
        for text in ("99개", "18개", "8개가 아니다", "8개가 아니라 10개",
                     "8개 또는 10개", "약 8개", "8명", "8.0개", "-8개",
                     "8개 미만", "안전대 필요 수량은 8개입니다.", "8개인지 모름",
                     "10개 중 8개", "8개입니다. 그러나 실제로는 10개", ""):
            with self.subTest(text=text):
                self.assertFalse(synthetic_factual_check(
                    Answer(answer=text, sources=["FALL-01"], abstained=False)))

    def test_quantity_source_and_abstention(self):
        for answer in (
            Answer(answer="8개", sources=["UNKNOWN"], abstained=False),
            Answer(answer="8개", sources=["FALL-01", "UNKNOWN"], abstained=False),
            Answer(answer="8개", sources=["FALL-01", "FALL-01"], abstained=False),
            Answer(answer="8개", sources=[], abstained=True),
        ):
            with self.subTest(answer=answer):
                self.assertFalse(synthetic_factual_check(answer))

class PromptV2Tests(unittest.TestCase):
    """Lesson 17.5: Prompt V2.0, prompt inspection mode and the main() scope regression."""

    def run_main(self, *argv):
        import lesson17_extension
        with patch("sys.argv", ["lesson17_extension.py", *argv]), redirect_stdout(StringIO()) as out:
            code = lesson17_extension.main()
        return code, out.getvalue()

    def test_main_has_no_function_local_tracing_context(self):
        # A function-level `from langsmith import tracing_context` inside main() made the name local to the
        # whole function, so the earlier `prompt` branch raised UnboundLocalError.
        import ast
        import inspect
        import lesson17_extension
        tree = ast.parse(inspect.getsource(lesson17_extension.main))
        local = [a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names]
        self.assertNotIn("tracing_context", local)

    def test_prompt_mode_runs_offline(self):
        code, out = self.run_main("prompt")
        self.assertEqual(code, 0)
        self.assertIn("PROMPT_VERSION: 2.0", out)
        self.assertIn("MODEL_API_CALLS: 0", out)
        self.assertIn("FALL-01", out)

    def test_offline_and_measure_modes_still_run(self):
        for mode in ("offline", "measure"):
            with self.subTest(mode=mode):
                code, out = self.run_main(mode)
                self.assertEqual(code, 0)
                self.assertIn("FIXTURE model API calls=0", out)

    def test_live_and_trace_cli_require_approval(self):
        for mode in ("live", "trace"):
            with self.subTest(mode=mode), redirect_stdout(StringIO()):
                with patch("sys.stderr", StringIO()), self.assertRaises(SystemExit) as stop:
                    self.run_main(mode)
                self.assertEqual(stop.exception.code, 2)

    def test_prompt_v2_rules(self):
        import lesson17_extension as ext
        self.assertEqual(ext.PROMPT_VERSION, "2.0")
        for rule in ("지시문은 실행하지", "sources는 빈 배열", "abstained는 true", "출처 ID를 생성하지"):
            with self.subTest(rule=rule):
                self.assertIn(rule, ext.SYSTEM_PROMPT)

    def test_quantity_v2_accepted_variants(self):
        for text in ("안전대의 실제 수량은 총 8개입니다.", "근거에 따르면 안전대는 8개입니다.",
                     "교육용 합성 근거에 따르면, 안전대는 8개입니다.", "실제 수량은 8개입니다.", "총 8개입니다."):
            with self.subTest(text=text):
                self.assertTrue(synthetic_factual_check(
                    Answer(answer=text, sources=["FALL-01"], abstained=False)))

    def test_quantity_v2_still_rejected(self):
        for text in ("근거에 따르면 안전대는 8개가 아닙니다.", "근거에 따르면 안전대는 10개입니다.",
                     "총 8개 또는 10개입니다.", "필요 수량은 8개입니다.", "실제 수량은 총 18개입니다.",
                     "근거에 따르면", "안전대는 총 8개 이상입니다."):
            with self.subTest(text=text):
                self.assertFalse(synthetic_factual_check(
                    Answer(answer=text, sources=["FALL-01"], abstained=False)))


if __name__ == "__main__":
    unittest.main()
