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
    reason_code: Any = None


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
    reason_code: Any = None


class ModelRouter:
    def __init__(self, lightweight: Model, advanced: Model, *, max_escalations: int = 1):
        if max_escalations < 0:
            raise ValueError("max_escalations must be non-negative")
        self.lightweight, self.advanced = lightweight, advanced
        self.max_escalations = max_escalations

    @staticmethod
    def _ids(value):
        if isinstance(value, str):
            value = (value,)
        if not isinstance(value, (tuple, list, set)):
            return ()
        return tuple(x.strip() for x in value if isinstance(x, str) and x.strip())

    @classmethod
    def _result(cls, raw: Any) -> ModelResult:
        if isinstance(raw, ModelResult):
            raw = vars(raw)
        if not isinstance(raw, Mapping):
            raise TypeError("model must return ModelResult or a mapping")
        decision = raw.get("decision", "HOLD")
        reason = raw.get("reason", "")
        if not isinstance(decision, str) or not isinstance(reason, str):
            raise TypeError("invalid model status")
        return ModelResult(decision.strip().upper(), reason.strip().casefold(),
                           cls._ids(raw.get("evidence")), raw.get("valid", True) is True,
                           int(raw.get("tokens", 0)), float(raw.get("cost", 0.0)), raw.get("reason_code"))

    @classmethod
    def _has_evidence(cls, event: Any) -> bool:
        return any(cls._ids(event.get(key) if isinstance(event, Mapping)
                            else getattr(event, key, None)) for key in ("source", "evidence"))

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
        return RouteResult(decision, result.reason, result.evidence, metrics, result.reason_code)

