from copy import deepcopy
from lesson25_lab import ManifestStore

def doc(h):
    return {"hash": h, "dimension": 1536}

def blocked(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")

initial = {f"D{i:02}": doc(f"fixture-{i}-v1")
           for i in range(1, 11)}
store = ManifestStore(initial)
candidate = deepcopy(initial)
candidate["D02"] = doc("fixture-2-v2")
candidate.pop("D03")
candidate.update({f"D{i:02}": doc(f"fixture-{i}-v1")
                  for i in range(11, 22)})
assert len(candidate) == 20
blocked(lambda: store.stage(candidate, approved=False))
assert store.active == initial and store.candidate is None
invalid = deepcopy(candidate)
invalid["D02"]["dimension"] = 768
blocked(lambda: store.stage(invalid, approved=True))
assert store.active == initial and store.candidate is None
diff = store.stage(candidate, approved=True)
assert len(diff["new"]) == 11
assert diff["changed"] == ["D02"]
assert diff["removed"] == ["D03"]
assert len(diff["unchanged"]) == 8
blocked(lambda: store.activate(verified=False))
assert store.active == initial
store.activate(verified=True)
assert store.active == candidate and "D03" not in store.active
store.rollback()
assert store.active == initial
assert store.previous is None
print("manifest_only", diff)
print("before=10 candidate=20 rollback=10")
print("PASS: synthetic manifest lifecycle")
