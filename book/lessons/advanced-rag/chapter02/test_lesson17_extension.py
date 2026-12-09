import unittest
from lesson17_lab import Answer
from lesson17_extension import offline, validate_sources, EVIDENCE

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

if __name__ == "__main__":
    unittest.main()
