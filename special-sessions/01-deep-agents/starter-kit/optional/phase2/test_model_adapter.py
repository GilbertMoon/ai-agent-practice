import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.pricing import call_cost
from langchain_core.messages import AIMessage
from model_adapter import build_service_model_router


class Settings:
    chat_model = "gpt-6-luna"
    def role_model(self, role):
        return {"coordinator": "gpt-6-luna", "research": "gpt-6.2-sol", "safety": "unknown-model"}[role]


def message(reason="ok", valid=True, evidence=None, model="gpt-6-luna"):
    import json
    return AIMessage(content=json.dumps({"decision": "ACTION", "reason": reason,
                                       "valid": valid, "evidence": evidence or ["D1"]}),
                     response_metadata={"model_name": model},
                     usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})


class ModelAdapterTests(unittest.TestCase):
    def test_disabled_and_lazy_factory(self):
        factory = Mock()
        self.assertIsNone(build_service_model_router(factory=factory))
        router = build_service_model_router(enabled=True, factory=factory, price=call_cost, settings=Settings())
        self.assertEqual(router.route({"source": ""}, []).decision, "HOLD")
        factory.assert_not_called()

    def test_role_selection_and_default(self):
        for role in (None, "coordinator", "research", "safety"):
            factory = Mock(return_value=Mock(invoke=Mock(return_value=message())))
            router = build_service_model_router(enabled=True, role=role, factory=factory,
                                                price=call_cost, settings=Settings())
            self.assertEqual(router.route({"source": "D1"}, ["D1"]).decision, "ACTION")
            factory.assert_called_once_with(role)

    def test_escalation_and_usage(self):
        factory = Mock(side_effect=lambda role: Mock(invoke=Mock(return_value=
            message("conflict" if role is None else "ok", model="gpt-6-luna" if role is None else "gpt-6.2-sol"))))
        router = build_service_model_router(enabled=True, advanced_role="research", factory=factory,
                                            price=call_cost, settings=Settings())
        result = router.route({"source": "D1"}, ["D1"])
        self.assertEqual((result.decision, len(result.calls), result.escalated), ("ACTION", 2, True))
        self.assertEqual((result.calls[0].input_tokens, result.calls[0].output_tokens), (10, 5))
        self.assertEqual(result.total_cost, sum(call_cost(x.model, 10, 5) for x in result.calls))

    def test_unknown_price_and_missing_usage(self):
        factory = Mock(return_value=Mock(invoke=Mock(return_value=message(model="unknown-model"))))
        router = build_service_model_router(enabled=True, role="safety", factory=factory, price=call_cost, settings=Settings())
        self.assertIsNone(router.route({"source": "D1"}, ["D1"]).total_cost)
        factory.return_value.invoke.return_value = {"decision": "ACTION", "reason": "ok", "evidence": ["D1"]}
        result = router.route({"source": "D1"}, ["D1"])
        self.assertIsNone(result.calls[0].input_tokens)
        self.assertIsNone(result.total_cost)

    def test_invalid_exception_and_unretrieved_evidence_hold(self):
        for response in (message(valid="false"), message(evidence=["other"]), "not-json"):
            factory = Mock(return_value=Mock(invoke=Mock(return_value=response)))
            router = build_service_model_router(enabled=True, factory=factory, price=call_cost, settings=Settings())
            self.assertEqual(router.route({"source": "D1"}, ["D1"]).decision, "HOLD")
        factory = Mock(return_value=Mock(invoke=Mock(side_effect=RuntimeError("no"))))
        router = build_service_model_router(enabled=True, factory=factory, price=call_cost, settings=Settings())
        self.assertEqual(router.route({"source": "D1"}, ["D1"]).decision, "HOLD")

    def test_same_model_skips_escalation(self):
        factory = Mock(return_value=Mock(invoke=Mock(return_value=message("conflict"))))
        router = build_service_model_router(enabled=True, advanced_role="coordinator", factory=factory,
                                            price=call_cost, settings=Settings())
        self.assertEqual(router.route({"source": "D1"}, ["D1"]).decision, "HOLD")
        factory.return_value.invoke.assert_called_once()


if __name__ == "__main__":
    unittest.main()
