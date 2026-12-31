import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from service_adapters import ApprovalValidity, CollectorRunner, group_briefings


class ServiceAdapterTests(unittest.TestCase):
    def test_collector_owns_dispatch_and_runner_polls_once_per_cycle(self):
        collector = Mock()
        collector.collect_once.side_effect = ["changed", "unchanged"]
        build = Mock(return_value=(collector, None))
        runner = CollectorRunner.fixture("user-a", 2, build=build)
        self.assertEqual(runner.run(interval=.001, iterations=2), ["changed", "unchanged"])
        build.assert_called_once_with("fixture", snapshot=2, dispatch_user="user-a")
        self.assertEqual(collector.collect_once.call_count, 2)

    def test_approval_passes_authenticated_owner(self):
        validity = Mock(return_value={"ok": False, "code": "EXPIRED"})
        self.assertEqual(ApprovalValidity(validity).check("u", "a")["code"], "EXPIRED")
        validity.assert_called_once_with("a", "u")
        with self.assertRaises(ValueError):
            ApprovalValidity(validity).check("", "a")

    def test_briefing_groups_by_owner_and_omits_empty(self):
        notices = [SimpleNamespace(owner="a", event_id="E1", version=1),
                   SimpleNamespace(owner="a", event_id="E2", version=2),
                   SimpleNamespace(owner="b", event_id="E3", version=1)]
        result = group_briefings(notices)
        self.assertEqual([len(x.items) for x in result], [2, 1])
        self.assertIn("E2 v2", result[0].text)
        self.assertEqual(group_briefings([]), [])


if __name__ == "__main__":
    unittest.main()
