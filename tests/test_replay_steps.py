"""Offline step alignment preserves both recordings and exposes no payload."""

import json
from copy import deepcopy

import pytest

from bluefold import api, traces
from bluefold.replay_steps import compare


def event(label, kind="tool", status="ok", parent=None, **extra):
    return dict(label=label, kind=kind, status=status, parent=parent, **extra)


def run(*events, **meta):
    return dict(events=list(events), **meta)


def test_refund_case_changes_only_its_recorded_reply(place):
    api.example_traces(place)
    with traces.store(place) as db:
        old, new = (traces.regression(db, version) for version in ("1.7", "1.8"))
    result = compare(old["RF-018"], new["RF-018"])
    assert result["status"] == "available" and result["reason"] is None
    assert result["firstDifference"] == 5
    assert result["rows"][5] == dict(before=5, after=5, change="changed", fields=["Label"])
    assert [r["change"] for r in result["rows"][:5]] == ["same"] * 5
    assert compare(old["RF-011"], new["RF-011"])["firstDifference"] is None


def test_compare_ignores_alias_usage_and_timing_never_returns_content():
    a = run(event("PRIVATE_LOG", alias="Tool 1", durationMs=20, startMs=5, inputTokens=500),
            prompt="PRIVATE_PROMPT", actual="PRIVATE_RESPONSE", check=dict(id="PRIVATE_ID"))
    b = run(event("PRIVATE_LOG", alias="Tool 2", durationMs=300, startMs=None, inputTokens=50))
    original = deepcopy((a, b))
    result = compare(a, b)
    assert result == dict(status="available", reason=None, firstDifference=None,
                          rows=[dict(before=0, after=0, change="same", fields=[])])
    assert (a, b) == original
    assert "PRIVATE" not in json.dumps(result)


@pytest.mark.parametrize(("reverse", "change"), [(False, "added"), (True, "removed")])
def test_retry_between_calls_preserves_later_steps(reverse, change):
    failure = event("Lookup", status="error")
    good = event("Lookup")
    reply = event("Reply", kind="message")
    a, b = run(failure, good, reply), run(failure, failure, good, reply)
    result = compare(b, a) if reverse else compare(a, b)
    assert result["firstDifference"] == 1
    assert [row["change"] for row in result["rows"]] == ["same", change, "same", "same"]
    gap = result["rows"][1]
    assert gap["before"] == (1 if reverse else None)
    assert gap["after"] == (None if reverse else 1)
    assert not gap["fields"]


def test_status_change_and_inserted_step_align_around_matching_call():
    before = run(event("Lookup", status="error"), event("Finalize"), event("Send"))
    after = run(event("Lookup"), event("Check"), event("Finalize"), event("Write", kind="model", status="unknown"))
    result = compare(before, after)
    assert result["firstDifference"] == 0
    assert result["rows"] == [
        dict(before=0, after=0, change="changed", fields=["Status"]),
        dict(before=None, after=1, change="added", fields=[]),
        dict(before=1, after=2, change="same", fields=[]),
        dict(before=2, after=3, change="changed", fields=["Kind", "Label", "Status"]),
    ]


def test_shifted_parents_include_forward_references_and_removed_parent_is_not_a_root():
    before = run(event("Nested", parent=1), event("Task", kind="agent"), event("Lookup", parent=1))
    after = run(event("Start"), event("Nested", parent=2), event("Task", kind="agent"), event("Lookup", parent=2))
    assert [r["change"] for r in compare(before, after)["rows"]] == ["added", "same", "same", "same"]
    shifted = run(event("Nested", parent=1), event("Task", kind="agent"), event("Lookup", parent=0))
    result = compare(before, shifted)
    assert result["firstDifference"] == 2 and result["rows"][2]["fields"] == ["Parent"]
    root = run(event("Lookup"))
    nested = run(event("Task", kind="agent"), event("Lookup", parent=0))
    assert compare(nested, root)["rows"][1]["fields"] == ["Parent"]
    assert compare(root, nested)["rows"][1]["fields"] == ["Parent"]


@pytest.mark.parametrize("record", [
    run(), run(event("Recorded answer"), answerOnly=True), run(event("Recorded answer"), promptTrial=True),
    run(event("Workflow process"), workflowId="PRIVATE"), run(event("Workflow process"), reproductionId="PRIVATE"),
    run(event("No final step", running=True)), run(event("Step"), steps=2), run(event("Step", status="pending")),
    run(event("Unknown", kind="bad")), run(event("Bad", parent=-1)), run(event("Bad", parent=True)),
    run(event("Cycle", parent=1), event("Cycle", parent=0)), run(event("Bad", parent=9)),
    run({"kind": "message"}), run(None), run(*([event("Long")] * 5001)),
])
def test_no_alignment_on_placeholders_or_invalid_steps(record):
    other = run(event("Step"))
    for result in (compare(record, other), compare(other, record)):
        assert result["status"] == "unavailable" and result["reason"]
        assert result["rows"] == [] and result["firstDifference"] is None
        assert "PRIVATE" not in json.dumps(result)


def test_explicit_workflow_steps_are_comparable():
    read = event("Read", parent=0)
    baseline = run(event("Agent run", kind="agent"), read, workflowId="a", workflowSteps=True)
    rerun = run(event("Agent run", kind="agent"), event("Write", parent=0), read, reproductionId="b", workflowSteps=True)
    assert compare(baseline, rerun)["rows"][1]["change"] == "added"


def test_long_identical_chain_and_distant_edits_remain_deterministic():
    chain = [event("Retry", parent=i + 1 if i < 4999 else None) for i in range(5000)]
    result = compare(run(*chain), run(*chain))
    assert len(result["rows"]) == 5000 and result["firstDifference"] is None
    changed = [dict(e) for e in chain]
    changed[1]["status"] = changed[-2]["status"] = "error"
    result = compare(run(*chain), run(*changed))
    assert result["firstDifference"] == 1
    assert [row["after"] for row in result["rows"] if row["change"] != "same"] == [1, 4998]


def test_large_divergent_runs_have_no_partial_or_guessed_alignment():
    a = run(*([event("A")] * 1000))
    b = run(*([event("B")] * 1000))
    result = compare(a, b)
    assert result["status"] == "unavailable"
    assert result["firstDifference"] is None and result["rows"] == []
