"""Injectable, bounded model escalation policy for SafetyMate events.

This module never creates a provider client. Production adapters are supplied
by the host service; tests can use FakeModel without credentials or network.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter
from collections.abc import Mapping
from typing import Any, Protocol


class Model(Protocol):
    def invoke(self, event: Any) -> Any: ...


@dataclass(frozen=True)
class ModelResult:
    decision: str
    reason: str
    evidence: tuple[str, ...] = ()
    valid: bool = True
    tokens: int = 0
    cost: float = 0.0


@dataclass
class ModelMetrics:
    calls: int = 0
    tokens: int = 0
    latency_ms: float = 0.0
    cost: float = 0.0
    tiers: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RouteResult:
    decision: str
    reason: str
    evidence: tuple[str, ...]
    metrics: ModelMetrics


class ModelRouter:
    def __init__(self, lightweight: Model, advanced: Model, *, max_escalations: int = 1):
        if max_escalations < 0:
            raise ValueError("max_escalations must be non-negative")
        self.lightweight, self.advanced = lightweight, advanced
        self.max_escalations = max_escalations

    @staticmethod
    def _result(raw: Any) -> ModelResult:
        if isinstance(raw, ModelResult):
            if type(raw.valid) is not bool:
                return ModelResult(raw.decision, raw.reason, raw.evidence, False, raw.tokens, raw.cost)
            return raw
        if not isinstance(raw, Mapping):
            raise TypeError("model must return ModelResult or a mapping")
        evidence = raw.get("evidence", ())
        if isinstance(evidence, str):
            evidence = (evidence,)
        return ModelResult(decision=str(raw.get("decision", "HOLD")).upper(),
                           reason=str(raw.get("reason", "")), evidence=tuple(evidence),
                           valid=(raw.get("valid", True) if type(raw.get("valid", True)) is bool else False),
                           tokens=int(raw.get("tokens", 0)),
                           cost=float(raw.get("cost", 0.0)))

    @staticmethod
    def _has_evidence(event: Any) -> bool:
        if isinstance(event, Mapping):
            values = (event.get("source"), event.get("evidence"))
        else:
            values = (getattr(event, "source", None), getattr(event, "evidence", None))
        for value in values:
            if isinstance(value, str) and value.strip():
                return True
            if isinstance(value, (list, tuple, set)) and any(str(item).strip() for item in value):
                return True
            if value is not None and not isinstance(value, (str, list, tuple, set)) and bool(value):
                return True
        return False

    def route(self, event: Any) -> RouteResult:
        metrics = ModelMetrics()
        if not self._has_evidence(event):
            return RouteResult("HOLD", "no evidence", (), metrics)
        result = None
        for tier, model in [("lightweight", self.lightweight)] + [
            ("advanced", self.advanced)
        ] * self.max_escalations:
            started = perf_counter()
            try:
                result = self._result(model.invoke(event))
            except Exception as exc:  # provider failures abstain safely
                metrics.calls += 1
                metrics.tiers.append(tier)
                metrics.latency_ms += (perf_counter() - started) * 1000
                return RouteResult("HOLD", f"model_error:{type(exc).__name__}", (), metrics)
            metrics.calls += 1
            metrics.tiers.append(tier)
            metrics.latency_ms += (perf_counter() - started) * 1000
            metrics.tokens += result.tokens
            metrics.cost += result.cost
            if result.decision == "ACTION" and not result.evidence:
                result = ModelResult("HOLD", "action_without_evidence", (), result.valid,
                                     result.tokens, result.cost)
            escalate = result.reason.casefold() in {"conflict", "invalid", "output_validation_failed"} or not result.valid
            if not escalate:
                break
            if tier == "advanced":
                break
        if result is None:
            return RouteResult("HOLD", "no_model_result", (), metrics)
        unresolved = (not result.valid or result.reason.casefold() in
                      {"conflict", "invalid", "output_validation_failed"})
        decision = result.decision if result.decision in {"ACTION", "SILENT", "HOLD"} and not unresolved else "HOLD"
        if decision == "ACTION" and not result.evidence:
            decision = "HOLD"
        return RouteResult(decision, result.reason, result.evidence, metrics)
