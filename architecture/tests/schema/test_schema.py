"""Schema (Draft 2020-12) + integrity: SYNTHETIC positive fixtures pass, mutated negatives fail."""
import copy
import json

import pytest
from axpaths import ARCH, load
from validate_public_data import FILES, integrity, schema_errors

SYN = ARCH / "tests" / "fixtures" / "synthetic" / "valid"


def syn():
    return {f: load(SYN / f) for f in FILES}


def all_errors(d):
    errs = []
    for f, sch in FILES.items():
        errs += schema_errors(d[f], sch)
    if errs:
        return errs
    return integrity(d)[0]


def test_every_schema_is_draft_2020_12_and_closed():
    for p in (ARCH / "schemas").glob("*.schema.json"):
        s = load(p)
        assert s["$schema"] == "https://json-schema.org/draft/2020-12/schema", p.name
        assert s.get("additionalProperties") is False, p.name


def test_synthetic_positive_fixtures_pass():
    d = syn()
    assert all_errors(d) == []
    assert schema_errors(load(SYN / "chapters.json"), "chapters.schema.json") == []
    assert all("SYNTHETIC" in json.dumps(v, ensure_ascii=False) for v in d.values())


def test_real_chapter02_data_passes():
    d = {f: load(ARCH / "chapter02" / f) for f in FILES}
    assert all_errors(d) == []
    assert schema_errors(load(ARCH / "chapters.json"), "chapters.schema.json") == []


def _set(path, value):
    def f(d):
        f_, *keys = path
        o = d[f_]
        for k in keys[:-1]:
            o = o[k]
        o[keys[-1]] = value
    return f


NEG = {
    "extra_property": lambda d: d["public_release.json"].update({"secret": "x"}),
    "bad_release_id": _set(["public_release.json", "release_id"], "r1"),
    "bad_release_status": _set(["public_release.json", "release_status"], "LIVE"),
    "unknown_edge_kind": _set(["public_execution_flow.json", "edges", 0, "kind"], "TELEPORT"),
    "unknown_mode": _set(["public_execution_flow.json", "modes"], ["MOCK", "PROD"]),
    "private_source_url": _set(["public_function_map.json", "symbols", 0, "source"],
                               {"status": "PUBLIC_VERIFIED", "path": "completed-examples/advanced-rag/chapter02/a.py",
                                "start_line": 1, "end_line": 2,
                                "url": "https:" + "//github.com/someone/other-repo/blob/" + "a" * 40 + "/a.py#L1-L2"}),
    "not_public_with_path": _set(["public_function_map.json", "symbols", 0, "source"],
                                 {"status": "NOT_PUBLIC", "path": "completed-examples/advanced-rag/chapter02/a.py"}),
    "public_verified_without_url": _set(["public_function_map.json", "symbols", 0, "source"],
                                        {"status": "PUBLIC_VERIFIED", "path": "completed-examples/advanced-rag/chapter02/a.py",
                                         "start_line": 1, "end_line": 2}),
    "bad_block_id": _set(["public_function_map.json", "symbols", 0, "block_ids"], ["block-1"]),
    "public_source_wrong_repo": _set(["public_release.json", "public_source"],
                                     {"repo": "someone/else", "commit": "a" * 40,
                                      "base_path": "completed-examples/advanced-rag/chapter02", "approved": True}),
    # integrity (schema-valid but inconsistent)
    "unknown_block_ref": _set(["public_function_map.json", "symbols", 0, "block_ids"], ["bb.service.missing"]),
    "unknown_symbol_ref": _set(["public_execution_flow.json", "occurrences", 0, "symbol_id"], "sym.missing"),
    "dangling_edge": _set(["public_execution_flow.json", "edges", 0, "to"], "nowhere"),
    "duplicate_occurrence": lambda d: d["public_execution_flow.json"]["occurrences"].append(
        copy.deepcopy(d["public_execution_flow.json"]["occurrences"][0])),
    "global_id_collision": _set(["public_execution_flow.json", "edges", 0, "edge_id"], "syn-ui"),
    "external_count_mismatch": _set(["public_execution_flow.json", "scenarios", 1, "external_calls", "chat_api"], 0),
    "hidden_external_call_in_mock": _set(["public_execution_flow.json", "scenarios", 0, "edge_ids"], ["e-syn-post", "e-syn-chat"]),
    "external_request_to_non_external": _set(["public_execution_flow.json", "edges", 1, "to"], "syn-ui"),
    "http_request_to_external": _set(["public_execution_flow.json", "edges", 0, "to"], "syn-chat"),  # e-syn-post is HTTP_REQUEST
    "default_mode_not_in_modes": _set(["public_execution_flow.json", "default_mode"], "FIXTURE"),
    "missing_default_scenario": _set(["public_execution_flow.json", "pipelines", 0, "default_scenario"], "absent"),
    "chapter_release_mismatch": _set(["public_change_summary.json", "release_id"], "ch09-r2"),
    "alias_to_missing_id": _set(["public_change_summary.json", "id_aliases"], {"old-id": "missing-id"}),
    "mode_inconsistent_occurrence": _set(["public_execution_flow.json", "scenarios", 0, "occurrence_ids"],
                                         ["syn-ui", "syn-api", "syn-chat"]),
}


@pytest.mark.parametrize("name", sorted(NEG))
def test_synthetic_negative_fixture_fails(name):
    d = syn()
    NEG[name](d)
    assert all_errors(d), f"negative case {name} unexpectedly passed"


def test_chapters_published_needs_route():
    c = load(SYN / "chapters.json")
    c["chapters"][0]["route"] = None
    assert schema_errors(c, "chapters.schema.json")
