import importlib.util
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / 'backend'))
from model_adapter import ServiceRoute
from server_decision_adapter import finalize_route

spec = importlib.util.spec_from_file_location('cp04_decisions', KIT / 'checkpoints/cp04/backend/app/decisions.py')
cp04 = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cp04
spec.loader.exec_module(cp04)


class ServerDecisionTests(unittest.TestCase):
    def test_actual_cp04_action_and_overrides(self):
        route = ServiceRoute('ACTION', 'ok', ('D1',), [])
        evidence = {'D1': {'text': '작업 안전 근거'}}
        for report, expected, override in [('확인 [[D1]]', 'ACTION', None),
                                            (None, 'HOLD', 'ACTION_WITHOUT_REPORT'),
                                            ('확인 필요', 'HOLD', 'REPORT_WITHOUT_CITATIONS'),
                                            ('확인 [[other]]', 'HOLD', 'INVALID_CITATIONS')]:
            with self.subTest(report=report):
                result = finalize_route(route, evidence, report, decisions=cp04)
                self.assertEqual(result.final_decision, expected)
                self.assertEqual(result.requires_approval, expected == 'ACTION')
                if override: self.assertTrue(any(x.startswith(override) for x in result.overrides))

    def test_untrusted_and_empty_evidence(self):
        route = ServiceRoute('ACTION', 'ok', ('D1',), [])
        self.assertEqual(finalize_route(route, {}, '[[D1]]', decisions=cp04).final_decision, 'HOLD')
        self.assertEqual(finalize_route(route, {'D1': {'text':' '}}, '[[D1]]', decisions=cp04).final_decision, 'HOLD')
        self.assertEqual(finalize_route(route, {'D2': {'text':'valid'}}, '[[D1]]', decisions=cp04).final_decision, 'HOLD')

    def test_non_action(self):
        for status in ('HOLD', 'SILENT'):
            result = finalize_route(ServiceRoute(status, 'ok', (), []), {}, None, decisions=cp04)
            self.assertEqual(result.final_decision, status)
            self.assertFalse(result.requires_approval)


if __name__ == '__main__': unittest.main()
