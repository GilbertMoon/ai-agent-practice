import asyncio
import hashlib
import json
from time import monotonic

class IndexHarness:
    def __init__(self):
        self.completed = {}
        self.uncertain = {}
        self.embeds = 0
        self.writes = 0

    async def run(self, owner, key, spec, approved=True,
                  fault="none", budget=3, deadline=1.0,
                  timeout=.02, embedding_budget=1):
        if type(budget) is not int or not 1 <= budget <= 3:
            raise ValueError("invalid parser budget")
        if not 0 <= deadline <= 60 or not 0 < timeout <= 5:
            raise ValueError("invalid time limits")
        if type(embedding_budget) is not int or embedding_budget < 0:
            raise ValueError("invalid embedding budget")
        digest = hashlib.sha256(json.dumps(
            spec, sort_keys=True).encode()).hexdigest()
        identity = (owner, key)
        calls = 0
        trace = []
        def result(status):
            return {"status": status, "parser_calls": calls,
                    "embeds_total": self.embeds,
                    "writes_total": self.writes, "trace": trace}

        if spec.get("artifact") != "SYN-PDF-01":
            return result("UNAPPROVED_ARTIFACT")
        if identity in self.uncertain:
            return result("RECOVERY_REQUIRED" if
                          self.uncertain[identity] == digest
                          else "KEY_CONFLICT")
        if identity in self.completed:
            return result("REPLAYED" if self.completed[identity]
                          == digest else "KEY_CONFLICT")
        end = monotonic() + deadline
        for attempt in (1, 2):
            if monotonic() >= end:
                return result("DEADLINE_EXCEEDED")
            if calls >= budget:
                return result("BUDGET_EXHAUSTED")
            calls += 1
            error = None
            try:
                if fault == "timeout" and attempt == 1:
                    await asyncio.wait_for(asyncio.sleep(timeout * 4),
                                           min(timeout, end-monotonic()))
                elif fault == "transient" and attempt == 1:
                    error = "TRANSIENT"
                elif fault == "permanent":
                    error = "PERMANENT"
            except TimeoutError:
                error = "TIMEOUT"
            trace.append({"attempt": attempt, "error": error})
            if monotonic() >= end:
                return result("DEADLINE_EXCEEDED")
            if error == "PERMANENT":
                return result("TOOL_ERROR")
            if not error:
                break
            if attempt == 2:
                return result("TOOL_ERROR")
            if calls >= budget:
                return result("BUDGET_EXHAUSTED")
            if end-monotonic() <= .005:
                return result("DEADLINE_EXCEEDED")
            await asyncio.sleep(.005)
        if fault == "quality":
            return result("QUALITY_HOLD")
        if approved is not True:
            return result("APPROVAL_BLOCKED")
        if embedding_budget < 1:
            return result("EMBED_BUDGET_EXHAUSTED")
        if monotonic() >= end:
            return result("DEADLINE_EXCEEDED")
        self.embeds += 1
        if fault == "store_unknown":
            self.uncertain[identity] = digest
            return result("RECOVERY_REQUIRED")
        self.writes += 1
        self.completed[identity] = digest
        return result("COMPLETED")

async def main():
    spec = {"artifact": "SYN-PDF-01", "version": "v1",
            "sha256": hashlib.sha256(b"synthetic").hexdigest(),
            "chunk_size": 800, "overlap": 100,
            "embedding_model": "fixture"}
    cases = [
        ("normal", {}, "COMPLETED", 1),
        ("retry", {"fault": "transient"}, "COMPLETED", 2),
        ("timeout", {"fault": "timeout"}, "COMPLETED", 2),
        ("permanent", {"fault": "permanent"}, "TOOL_ERROR", 1),
        ("deadline", {"deadline": 0}, "DEADLINE_EXCEEDED", 0),
        ("budget", {"fault": "transient", "budget": 1},
         "BUDGET_EXHAUSTED", 1),
        ("quality", {"fault": "quality"}, "QUALITY_HOLD", 1),
        ("reject", {"approved": False}, "APPROVAL_BLOCKED", 1),
        ("embed-budget", {"embedding_budget": 0},
         "EMBED_BUDGET_EXHAUSTED", 1),
        ("unknown", {"fault": "store_unknown"}, "RECOVERY_REQUIRED", 1)]
    for key, kwargs, expected, calls in cases:
        h = IndexHarness()
        r = await h.run("A", key, spec, **kwargs)
        assert r["status"] == expected and r["parser_calls"] == calls
        assert h.writes == int(expected == "COMPLETED")
        assert h.embeds == int(expected in
                              ("COMPLETED", "RECOVERY_REQUIRED"))
        if expected == "RECOVERY_REQUIRED":
            again = await h.run("A", key, spec)
            assert again["status"] == "RECOVERY_REQUIRED"
            assert again["parser_calls"] == 0
            assert h.embeds == 1 and h.writes == 0
        print(key, r)
    h = IndexHarness()
    first = await h.run("A", "job-1", spec)
    replay = await h.run("A", "job-1", spec)
    conflict = await h.run("A", "job-1", {**spec, "chunk_size": 1000})
    assert first["status"] == "COMPLETED"
    assert replay["status"] == "REPLAYED" and replay["parser_calls"] == 0
    assert conflict["status"] == "KEY_CONFLICT"
    assert h.embeds == h.writes == 1
    print("idempotency", first, replay, conflict)

asyncio.run(main())
