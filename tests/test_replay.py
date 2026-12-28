"""A recorded comparison never runs a program or changes a project."""

import json
import sqlite3

import pytest

from bluefold import api, traces, workflow_runner
from bluefold.engine import Problem, tasks


def _add(place, version, **changes):
    row = dict(id="store", prompt="PRIVATE_Task", expected="ok", response="ok")
    key = api.import_agent_run(place, version, [dict(row, **changes)])["focus"]
    return api.trace(place, key)


def _compare(project, a, b):
    return api.replay_case(project, a["id"], a["revision"], b["id"], b["revision"])


def test_recorded_replay_is_read_only_even_on_an_older_database(place, monkeypatch):
    api.example_traces(place)
    items = {t["version"]: t for t in api.traces(place) if t["name"] == "RF-018"}
    a, b = items["1.7"], items["1.8"]
    file = place / "eval/traces.sqlite3"
    with sqlite3.connect(file) as db:
        db.execute("DROP TABLE reproductions")
    db.close()
    snapshot = file.read_bytes()
    monkeypatch.setattr(tasks, "begin", lambda *args: pytest.fail("Playback started a job"))
    monkeypatch.setattr(workflow_runner, "configured", lambda *args: pytest.fail("Playback consulted a workflow"))
    choices = api.replay_options(place, a["id"], a["revision"])
    assert choices == dict(matches=[dict(version="1.8", id=b["id"], revision=b["revision"])], excluded=0, history=[])
    data = _compare(place, a, b)
    assert _compare(place, a, b) == data
    comparison = data["comparison"]
    assert comparison["comparable"] and not comparison["sameAnswer"]
    assert (comparison["before"], comparison["after"]) == ("fail", "pass")
    assert comparison["steps"]["firstDifference"] == 5
    assert comparison["steps"]["rows"][5]["fields"] == ["Label"]
    assert data["other"]["events"][5]["label"] == "Reply · unknown"
    assert "expected" not in data["other"] and "prompt" not in data["other"]
    assert file.read_bytes() == snapshot


def test_exclude_unrelated_versions_and_revalidate_both_revisions(place):
    a = _add(place, "a")
    b = _add(place, "b")
    others = [_add(place, "changed", prompt="different"), _add(place, "ref", expected="other"),
              _add(place, "sample", simulated=True), _add(place, "unrelated", id="other")]
    options = api.replay_options(place, a["id"], a["revision"])
    assert [t["id"] for t in options["matches"]] == [b["id"]]
    assert options["excluded"] == 3
    for item in [a, *others]:
        with pytest.raises(Problem, match="another version"):
            _compare(place, a, item)
    for left, right in ((dict(a, revision=0), b), (a, dict(b, revision=0))):
        with pytest.raises(Problem, match="trace changed"):
            _compare(place, left, right)
    changed = api.label_trace(place, b["id"], b["revision"], b["prompt"], "ok", "ok", "none")
    with pytest.raises(Problem, match="Regression"):
        _compare(place, a, changed)
    assert not api.replay_options(place, a["id"], a["revision"])["matches"]


@pytest.mark.parametrize(("change", "reason"), [
    (dict(fingerprint="PRIVATE_other"), "check_changed"), ({}, "source_changed"),
])
def test_no_inferred_improvement_or_step_playback_from_answer_files(place, change, reason):
    check = dict(id="PRIVATE_check", kind="state", fingerprint="PRIVATE_rule")
    state = dict(source="live", runId="PRIVATE_run", fingerprint="PRIVATE_state")
    a = _add(place, "baseline", verdict="fail", check=check, state=state)
    b = _add(place, "candidate", verdict="pass", check=dict(check, **change),
             state=dict(state, runId="PRIVATE_other", source="live" if change else "replay"))
    data = _compare(place, a, b)
    pair = data["comparison"]
    assert pair["sameAnswer"] and not pair["comparable"] and pair["evidenceReason"] == reason
    assert (pair["before"], pair["after"]) == ("fail", "pass")
    assert pair["steps"]["status"] == "unavailable" and not pair["steps"]["rows"]
    assert "PRIVATE" not in json.dumps(data)
    assert "PRIVATE" not in json.dumps(api.replay_options(place, a["id"], a["revision"]))


def test_prompt_simulation_cannot_stand_in_for_a_rerun(place):
    first = _add(place, "original", response="wrong")
    stamp = api.regression_suite(place, "original")["stamp"]
    traces.score(place, "original", "simulation", stamp, [dict(id="store", response="ok")], simulation=True)
    second = next(t for t in api.traces(place) if t["version"] == "simulation")
    result = _compare(place, first, second)
    assert result["other"]["promptTrial"] and result["other"]["answerOnly"]
    for comparison in (result["comparison"], _compare(place, second, first)["comparison"]):
        assert not comparison["comparable"]
        assert comparison["evidenceReason"] == "simulation"
        assert comparison["steps"]["status"] == "unavailable"
