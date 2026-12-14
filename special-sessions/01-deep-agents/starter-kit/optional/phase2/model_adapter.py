"""Optional Phase 1 model bridge. Results are proposals requiring server validation."""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from model_router import ModelResult, ModelRouter


@dataclass
class CallRecord:
    model: str
    role: str | None
    tier: str
    input_tokens: int | None
    output_tokens: int | None
    cost: float | None
    latency_ms: float


@dataclass
class ServiceRoute:
    decision: str
    reason: str
    evidence: tuple[str, ...]
    calls: list[CallRecord] = field(default_factory=list)

    @property
    def total_cost(self):
        return sum(c.cost for c in self.calls) if all(c.cost is not None for c in self.calls) else None

    @property
    def escalated(self):
        return any(c.tier == "advanced" for c in self.calls)


class ChatModelAdapter:
    def __init__(self, factory: Callable, role: str | None, tier: str, price: Callable, records: list):
        self.factory, self.role, self.tier, self.price, self.records = factory, role, tier, price, records
        self._model = None

    def invoke(self, event: Any):
        if self._model is None:
            self._model = self.factory(self.role)
        model = self._model
        started = time.perf_counter()
        response = model.invoke(event)
        latency = (time.perf_counter() - started) * 1000
        metadata = getattr(response, "response_metadata", {}) or {}
        usage = getattr(response, "usage_metadata", None) or metadata.get("token_usage") or {}
        inp = usage.get("input_tokens", usage.get("prompt_tokens"))
        out = usage.get("output_tokens", usage.get("completion_tokens"))
        name = metadata.get("model_name") or metadata.get("model") or getattr(model, "model_name", None) or getattr(model, "model", "unknown")
        cost = self.price(name, inp, out) if isinstance(inp, int) and isinstance(out, int) else None
        self.records.append(CallRecord(str(name), self.role, self.tier, inp, out, cost, latency))
        raw = getattr(response, "content", response)
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (ValueError, TypeError):
                raw = {"decision": "HOLD", "reason": "output_validation_failed", "valid": False}
        if not isinstance(raw, dict):
            raw = {"decision": "HOLD", "reason": "output_validation_failed", "valid": False}
        raw = dict(raw)
        raw["tokens"] = (inp + out) if isinstance(inp, int) and isinstance(out, int) else 0
        raw["cost"] = cost if cost is not None else 0
        return raw


class ServiceModelRouter:
    def __init__(self, lightweight, advanced, records, max_escalations):
        self.records = records
        self.router = ModelRouter(lightweight, advanced, max_escalations=max_escalations)

    def route(self, event, retrieved_ids):
        self.records.clear()
        allowed = set(ModelRouter._ids(retrieved_ids))
        if not allowed:
            return ServiceRoute("HOLD", "no evidence", (), [])
        result = self.router.route(event)
        decision, reason = result.decision, result.reason
        if decision == "ACTION" and (not result.evidence or not set(result.evidence) <= allowed):
            decision, reason = "HOLD", "unretrieved_evidence"
        return ServiceRoute(decision, reason, result.evidence, list(self.records))


def build_service_model_router(*, enabled=False, role=None, advanced_role=None,
                               factory=None, price=None, settings=None, max_escalations=1):
    """Return None by default. The result is a proposal; run server finalization separately."""
    if not enabled:
        return None
    if role not in (None, "coordinator", "research", "safety") or advanced_role not in (None, "coordinator", "research", "safety"):
        raise ValueError("unknown role")
    if factory is None:
        from app.runs import default_model
        factory = default_model
    if price is None:
        from app.pricing import call_cost
        price = call_cost
    if settings is None:
        from app.config import get_settings
        settings = get_settings()
    def name(r):
        return settings.role_model(r) if r else settings.chat_model
    if name(role) == name(advanced_role):
        max_escalations = 0
    records = []
    return ServiceModelRouter(ChatModelAdapter(factory, role, "lightweight", price, records),
                              ChatModelAdapter(factory, advanced_role, "advanced", price, records),
                              records, max_escalations)


def demo():
    class Settings:
        chat_model = "fixture-small"
        def role_model(self, role): return "fixture-large" if role == "safety" else self.chat_model
    class Model:
        def __init__(self, role): self.model_name = "fixture-large" if role == "safety" else "fixture-small"
        def invoke(self, event):
            mode = event["mode"]
            reason = "conflict" if mode in ("conflict", "failure") and self.model_name == "fixture-small" else "ok"
            if mode == "failure" and self.model_name == "fixture-large": reason = "invalid"
            return {"decision": "ACTION", "reason": reason, "evidence": ["D1"], "valid": reason != "invalid"}
    for label, source, mode in [("normal", "D1", "normal"), ("conflict", "D1", "conflict"),
                                ("no evidence", "", "normal"), ("advanced failure", "D1", "failure")]:
        router = build_service_model_router(enabled=True, advanced_role="safety", factory=Model,
                                            price=lambda *_: None, settings=Settings())
        result = router.route({"source": source, "mode": mode}, ["D1"] if source else [])
        print(f"{label}: models={[c.model for c in result.calls]} calls={len(result.calls)} "
              f"escalated={result.escalated} tokens=unmeasured cost=N/A decision={result.decision} (fixture)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", required=True)
    parser.parse_args()
    demo()
