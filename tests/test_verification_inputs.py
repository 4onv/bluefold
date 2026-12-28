"""External checks are explicit metadata. Only comparison tokens survive the local import."""

import copy
import json
import os
import sys

import pytest

from bluefold import agent_run, api, traces, workflow_runner
from bluefold.engine import Problem

CHECK = dict(id="PRIVATE_check@1", fingerprint="PRIVATE_rule", kind="state", name="PRIVATE_label")
STATE = dict(source="live", fingerprint="PRIVATE_snapshot", runId="PRIVATE_01")
ROW = dict(id="save", prompt="Save the current item", expected="saved", response="saved", verdict="fail",
           check=CHECK, state=STATE)


def saved(place, version="old"):
    with traces.store(place) as db:
        record = traces.regression(db, version)["save"]
        assert traces.summary(record) == traces.regression(db, version, summaries=True)["save"]
        return record


def test_check_and_state_are_compared_without_sharing_identifiers(place):
    row = copy.deepcopy(ROW)
    key = api.import_agent_run(place, "old", [row])["focus"]
    assert row == ROW
    suite = api.regression_suite(place, "old")
    candidate = dict(row, verdict="pass", check=dict(CHECK, name="Renamed"), state=dict(STATE, runId="PRIVATE_02"))
    api.score_traces(place, "old", "new", suite["stamp"], [candidate])
    before, after = saved(place), saved(place, "new")
    assert before["check"] == after["check"] and "name" not in before["check"]
    assert before["state"]["fingerprint"] == after["state"]["fingerprint"]
    assert before["state"]["runId"] != after["state"]["runId"]
    assert b"PRIVATE_" not in (place / "eval/traces.sqlite3").read_bytes()

    trace = api.trace(place, key)
    for item in [trace, *api.traces(place)]:
        assert item["checkKind"] == "state" and item["stateSource"] == "live"
        assert "check" not in item and "state" not in item
    public = json.dumps([trace, api.traces(place), api.trace_message(place, key), suite, api.agent_efficiency(place, "old"),
                         api.monitor_insights(place), api.compare_traces(place, "old", "new"),
                         api.agent_scorecard(place, "old", "new"), api.decision_report(place, "old", "new")])
    for value in (before["check"]["id"], before["check"]["fingerprint"], before["state"]["fingerprint"],
                  before["state"]["runId"], "PRIVATE_"):
        assert value not in public


@pytest.mark.parametrize("source", ["live", "replay", "simulation"])
def test_optional_fields_and_explicit_origins(place, source):
    row = dict(ROW, check=dict(id="readback@1", fingerprint="same"), state=dict(source=source, fingerprint="same"))
    api.import_agent_run(place, "old", [row])
    before = saved(place)
    assert before["check"]["kind"] == "other" and "runId" not in before["state"]
    assert before["state"]["source"] == source and before["example"] is False
    assert before["check"]["fingerprint"] != before["state"]["fingerprint"]
    api.score_traces(place, "old", "next", api.regression_suite(place, "old")["stamp"],
                     [dict(id="save", response="saved", verdict="pass")])
    candidate = saved(place, "next")
    assert "check" not in candidate and "state" not in candidate


@pytest.mark.parametrize("key,value", [
    ("verdict", None), ("check", None), ("check", "PRIVATE_label"), ("check", {}),
    ("check", dict(CHECK, name=[])), ("check", dict(CHECK, extra="PRIVATE")),
    ("check", dict(CHECK, id="")), ("check", dict(CHECK, kind="live")),
    ("check", dict(CHECK, fingerprint=" PRIVATE")), ("check", dict(CHECK, id="x" * 257)),
    ("check", dict(CHECK, fingerprint="x" * 257)), ("check", dict(CHECK, name="x" * 101)),
    ("state", None), ("state", []), ("state", dict(STATE, snapshot="PRIVATE")),
    ("state", dict(STATE, source="observed")), ("state", dict(STATE, runId="\t")),
    ("state", dict(STATE, runId="x" * 257)), ("state", dict(STATE, fingerprint=12)),
])
def test_invalid_metadata_rolls_back_import_and_score_without_echoing_values(place, key, value):
    valid = dict(ROW, id="other")
    invalid = dict(ROW, **{key: value})
    with pytest.raises(Problem) as error:
        api.import_agent_run(place, "old", [valid, invalid])
    assert "PRIVATE" not in str(error.value)
    assert api.traces(place) == []
    api.import_agent_run(place, "old", [valid, ROW])
    with pytest.raises(Problem) as error:
        api.score_traces(place, "old", "next", api.regression_suite(place, "old")["stamp"], [valid, invalid])
    assert "PRIVATE" not in str(error.value)
    assert len(api.traces(place)) == 2


@pytest.mark.parametrize("field", ["prompt", "expected", "actual"])
def test_edit_invalidates_stale_identifiers_but_preserves_requirement(place, field):
    key = api.import_agent_run(place, "old", [ROW])["focus"]
    before = saved(place)
    fields = {name: before[name] for name in ("id", "prompt", "expected", "actual", "use")}
    same = api.label_trace(place, **fields, revision=before["revision"])
    assert saved(place)["check"] == before["check"] and saved(place)["state"] == before["state"]
    edited = api.label_trace(place, **(fields | {field: "new"}), revision=same["revision"])
    assert edited["id"] == key and edited["verdict"] == "unknown" and edited["checkMissing"]
    assert "check" not in saved(place) and "state" not in saved(place)
    assert "checkKind" not in edited and "stateSource" not in edited


def test_metadata_dependencies_and_separate_repeat_import(place):
    with pytest.raises(Problem, match="check"):
        api.import_agent_run(place, "old", [{k: v for k, v in ROW.items() if k != "check"}])
    with pytest.raises(Problem, match="verdict"):
        api.import_agent_run(place, "old", [{k: v for k, v in ROW.items() if k != "verdict"}])
    api.import_agent_run(place, "old", [ROW])
    stamp = api.regression_suite(place, "old")["stamp"]
    for key, error in (("check", "verdict"), ("state", "check")):
        with pytest.raises(Problem, match=error):
            api.trace_reliability(place, "old", stamp, [dict(id="save", trial="1", **{key: ROW[key]})], 2)


def test_repeats_compare_digests_to_stored_baseline_without_counting_it_as_a_trial(place):
    api.import_agent_run(place, "old", [ROW])
    stamp = api.regression_suite(place, "old")["stamp"]
    trials = [dict(ROW, trial=str(i), verdict="pass", state=dict(STATE, fingerprint="PRIVATE_new", runId=f"PRIVATE_{i}"))
              for i in (2, 3)]
    stats = api.trace_reliability(place, "old", stamp, trials, 2)
    assert stats["trials"] == stats["passes"] == 2
    assert stats["eligible"] == stats["passAllK"] == 1
    assert stats["evidenceGaps"] == stats["legacyChecks"] == 0
    assert "PRIVATE" not in json.dumps(stats)
    for changed in (
        dict(check=dict(CHECK, fingerprint="PRIVATE_new_rule")),
        dict(state=dict(trials[1]["state"], runId=STATE["runId"])),
        dict(state=dict(trials[1]["state"], fingerprint=STATE["fingerprint"])),
    ):
        stats = api.trace_reliability(place, "old", stamp, [trials[0], dict(trials[1], **changed)], 2)
        assert stats["evidenceGaps"] == stats["unscored"] == 1
        assert stats["passes"] == 2 and stats["passAllK"] is None
    assert len(api.traces(place)) == 1


@pytest.mark.parametrize("structured_baseline", [True, False])
def test_repeatability_cannot_mix_identified_and_unidentified_checks(place, structured_baseline):
    identified = dict(ROW, check=dict(id="a", fingerprint="b"))
    del identified["state"]
    legacy = {key: value for key, value in identified.items() if key != "check"}
    baseline, trial = (identified, legacy) if structured_baseline else (legacy, identified)
    api.import_agent_run(place, "old", [baseline])
    stamp = api.regression_suite(place, "old")["stamp"]
    stats = api.trace_reliability(place, "old", stamp, [dict(trial, trial=str(i)) for i in range(2)], 2)
    assert stats["eligible"] == stats["legacyChecks"] == 0
    assert stats["unscored"] == stats["evidenceGaps"] == 1
    assert stats["failures"] == 2 and stats["passAt1"] is None


@pytest.mark.parametrize("external", [False, True])
def test_legacy_approved_grades_do_not_hide_failures_without_check_identity(external):
    baseline = dict(name="save", use="regression", id="A", revision=3, outcome="fail", version="old")
    candidate = dict(baseline, id="B", outcome="pass", version="new")
    if external:
        baseline.update(outcome="pass", verdict="fail")
        candidate.update(verdict="pass")
    rows = [baseline, candidate]
    legacy = dict(evidence=dict(status="review"), reviewStamp=agent_run.review_stamp(rows))
    entry = dict(source=baseline, candidate=candidate, decision="keep", suite=legacy)
    agent_run.mark_reviewed(rows, [entry])
    assert baseline.get("reviewedWith") == (None if external else "B")


def test_workflow_rejects_unsupported_nested_data_before_storage():
    answer = dict(response="saved", verdict="pass", check=CHECK, state=dict(STATE, payload="PRIVATE"))
    with pytest.raises(Problem) as error:
        workflow_runner._validated(json.dumps(answer).encode(), 5)
    assert "PRIVATE" not in str(error.value)


@pytest.mark.skipif(os.name == "nt", reason="Run workflows in WSL 2")
def test_workflow_and_jsonl_share_the_same_identifiers(place):
    key = api.import_agent_run(place, "old", [ROW])["focus"]
    t = api.trace(place, key)
    plan = api.plan_trace_change(place, key, t["revision"], "workflow", "Check the saved item.")
    answer = dict(response="saved", verdict="pass", check=CHECK, state=STATE)
    command = [sys.executable, "-I", "-c", f"""
import json, sys, uuid
assert set(json.load(sys.stdin)) == {{"task", "instruction"}}
result = {answer!r}
result["state"]["runId"] = str(uuid.uuid4())
print(json.dumps(result))
"""]
    (place / "home/workflows.json").write_text(json.dumps({"demo": {"name": "Demo", "command": command}}))
    args = dict(project=place, id=key, revision=plan["revision"], workflow="demo", version="next", attempts=2)
    preview = api.workflow_preview(**args)
    job = api.run_workflow(**args, approved=True, stamp=preview["stamp"])
    finished = api.task(job["id"], wait=30)
    assert finished["state"] == "done", finished
    before, one, two = (saved(place, v) for v in ("old", "next", "next (2)"))
    assert before["check"] == one["check"] == two["check"]
    assert before["state"]["fingerprint"] == one["state"]["fingerprint"] == two["state"]["fingerprint"]
    assert one["state"]["runId"] != two["state"]["runId"]
    report = api.workflow_stability(place, "next")
    assert "PRIVATE" not in json.dumps([preview, finished, report])
    assert b"PRIVATE_" not in (place / "eval/traces.sqlite3").read_bytes()
