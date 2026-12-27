"""Paired prompt trials must preserve approval boundaries and never save a partial pair."""

import json

import pytest

from bluefold import agents, api, diagnosis, platforms, traces
from bluefold.engine import Problem

from .test_traces import STREAM, label, ref

CURRENT = "Read the result.\nRespond in one line."
PROPOSED = "Require a receipt before reporting success."


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("No agent discovery expected"))
    monkeypatch.setattr(agents, "ask", lambda *args, **kwargs: pytest.fail("Unexpected agent request"))


def add(project, name, version="PRIVATE_BUILD"):
    original = api.import_trace(project, STREAM, "PRIVATE_NAME_" + name, version)
    return label(project, original, prompt="Task " + name, expected="PRIVATE_GOLD_" + name, actual="PRIVATE_REPLY")


@pytest.fixture
def planned(tmp_path):
    add(tmp_path, "A")
    t = add(tmp_path, "B")
    return api.plan_trace_change(tmp_path, **ref(t), kind="prompt", note=PROPOSED, target="PRIVATE_TARGET")


def request(project, source, scope="suite", current=CURRENT, version="new"):
    packet = api.experiment_preview(project, **ref(source), scope=scope, current=current)
    return dict(**ref(source), version=version, agent="chosen", model="small", effort="low", current=current,
                scope=scope, stamp=packet["stamp"], preview=packet["message"])


def saved(project):
    with traces.store(project) as db:
        return [json.loads(row) for row, in db.execute("SELECT record FROM experiments")]


def answers(a="ok", b="ok"):
    return {"answers": [dict(row=2, response=b), dict(row=1, response=a)]}


@pytest.mark.parametrize("scope,current", [("suite", CURRENT), ("case", "")])
def test_only_two_approved_requests_and_one_local_result(tmp_path, planned, monkeypatch, scope, current):
    rows = ["A", "B"] if scope == "suite" else ["B"]
    packet = api.experiment_preview(tmp_path, **ref(planned), scope=scope, current=current)
    assert set(packet) == {"before", "after", "count", "message", "stamp", "inputs"}
    assert packet["count"] == len(rows)
    assert packet["inputs"] == ["Task " + k for k in rows]
    assert packet["before"] in packet["message"] and packet["after"] in packet["message"]
    assert not any(s in packet["message"] for s in ("PRIVATE_", planned["id"], str(tmp_path)))
    for field, value in (("before", current), ("after", PROPOSED)):
        data = json.loads(packet[field].split("\n\n")[-1])
        assert data == dict(instruction=value, inputs=[dict(row=n, task="Task " + k) for n, k in enumerate(rows, 1)])
    original = api.traces(tmp_path)
    calls = []

    def ask(agent, message, schema, *, model, effort, role, use, keep_out):
        assert agent == "chosen" and model == "small" and effort == "low" and use == "trial" and tmp_path in keep_out
        assert schema == diagnosis.TRIAL_SCHEMA and role == diagnosis.ROLE
        assert api.traces(tmp_path) == original and saved(tmp_path) == []
        calls.append(message)
        return {"answer": {"answers": [dict(row=n, response="PRIVATE_GOLD_" + k if len(calls) == 2 else "PRIVATE_CONTROL_" + k)
                                       for n, k in reversed(list(enumerate(rows, 1)))]}}

    monkeypatch.setattr(agents, "ask", ask)
    result = api.run_experiment(tmp_path, **request(tmp_path, planned, scope, current))
    assert calls == [packet["before"], packet["after"]]
    item, = saved(tmp_path)
    assert result == dict(experimentId=item["id"], control="new (control)", version="new", scored=len(rows), missing=2 - len(rows))
    assert len(item["id"]) == 32 and len(item["cases"]) == len(rows)
    assert (item["source"], item["revision"], item["agent"], item["model"], item["effort"]) == (planned["id"], planned["revision"], "chosen", "small", "low")
    assert item["scope"] == scope and item["current"] == current and item["instruction"] == PROPOSED
    assert item["baseline"] == planned["version"] and item["stamp"] == api.regression_suite(tmp_path, planned["version"])["stamp"]
    assert item["createdAt"] and "PRIVATE_GOLD_" not in json.dumps(item)
    for k, case in zip(rows, item["cases"], strict=True):
        for arm in ("baseline", "control", "candidate"):
            t = api.trace(tmp_path, case[arm]["id"])
            assert case[arm] == ref(t) and t["prompt"] == "Task " + k
            if arm == "baseline":
                assert t["version"] == planned["version"] and "experimentId" not in t
                continue
            assert t["version"] == (result["version"] if arm == "candidate" else result["control"])
            assert t["experimentId"] == item["id"] and t["experimentArm"] == arm
            assert (t["trialSource"], t["trialRevision"]) == (planned["id"], planned["revision"])
            assert t["answerOnly"] and t["promptTrial"] and not t["toolCalls"]
            assert t["durationMs"] is t["inputTokens"] is t["outputTokens"] is None
            assert t["actual"] == ("PRIVATE_GOLD_" if arm == "candidate" else "PRIVATE_CONTROL_") + k
            assert t["outcome"] == ("pass" if arm == "candidate" else "fail")
    summary = json.dumps(api.traces(tmp_path))
    assert all(token not in summary for token in ("PRIVATE_CONTROL", "PRIVATE_GOLD", "chosen", PROPOSED, "Read the result."))
    assert api.trace(tmp_path, planned["id"]) == planned


def test_invalid_approval_version_or_provider_never_sends(tmp_path, planned):
    params = request(tmp_path, planned)
    add(tmp_path, "C", "taken (control)")
    api.import_trace(tmp_path, STREAM, "unlabelled", "unlabelled-1")
    for edit in [dict(scope="case"), dict(scope="wrong"), dict(stamp=""), dict(preview=params["preview"] + " "),
                 dict(current="different"), dict(current=PROPOSED), dict(current="x" * 2001), dict(current=None),
                 dict(agent=""), dict(model="--flag"), dict(revision=True),
                 *(dict(version=v) for v in (planned["version"], "unlabelled-1", "taken", "x" * 31, " ", "v\n1"))]:
        with pytest.raises(Problem):
            api.run_experiment(tmp_path, **(params | edit))
    assert not saved(tmp_path)


def test_even_a_single_case_approval_is_bound_to_scope_and_full_baseline(tmp_path, planned):
    other = next(t for t in api.traces(tmp_path) if t["id"] != planned["id"])
    api.remove_trace(tmp_path, **ref(other))
    params = request(tmp_path, planned, scope="case")
    suite = request(tmp_path, planned)
    assert params["preview"] == suite["preview"] and params["stamp"] != suite["stamp"]
    with pytest.raises(Problem, match="changed"):
        api.run_experiment(tmp_path, **dict(params, scope="suite"))
    add(tmp_path, "C")
    with pytest.raises(Problem, match="changed"):
        api.run_experiment(tmp_path, **params)


@pytest.mark.parametrize("during", [1, 2])
@pytest.mark.parametrize("change", ["edit source", "extend baseline", "take control", "take candidate"])
def test_an_edit_between_requests_or_before_save_stops_the_pair(tmp_path, planned, monkeypatch, during, change):
    calls = []

    def ask(*args, **kwargs):
        calls.append(args[1])
        if len(calls) == during:
            if change == "edit source":
                api.plan_trace_change(tmp_path, **ref(planned), kind="prompt", note="Revised")
            elif change == "extend baseline":
                add(tmp_path, "extra")
            else:
                add(tmp_path, "other", "new (control)" if change == "take control" else "new")
        return dict(answer=answers())

    monkeypatch.setattr(agents, "ask", ask)
    with pytest.raises(Problem):
        api.run_experiment(tmp_path, **request(tmp_path, planned))
    assert len(calls) == during
    assert not saved(tmp_path) and not any("experimentId" in t for t in api.traces(tmp_path))


@pytest.mark.parametrize("during", [1, 2])
@pytest.mark.parametrize("bad", [
    None, {}, {"answers": []}, {"answers": [{"row": 1, "response": "ok"}]}, answers(""), answers(b="x" * 16001),
    *({"answers": [dict(row=1, response="ok"), invalid]} for invalid in [
        dict(row=1, response="duplicate"), dict(row=3, response="unknown"), dict(row=True, response="bool"),
        dict(row=2, response="valid", verdict="pass"), None,
    ]),
])
def test_invalid_agent_answers_leave_both_versions_empty(tmp_path, planned, monkeypatch, during, bad):
    calls = []

    def ask(*args, **kwargs):
        calls.append(args[1])
        return dict(answer=bad if len(calls) == during else answers())

    monkeypatch.setattr(agents, "ask", ask)
    before = api.traces(tmp_path)
    with pytest.raises(Problem):
        api.run_experiment(tmp_path, **request(tmp_path, planned))
    assert len(calls) == during and api.traces(tmp_path) == before and not saved(tmp_path)


def test_transaction_rolls_back_if_record_cannot_be_written(tmp_path, planned, monkeypatch):
    with traces.store(tmp_path, writing=True) as db:
        db.execute("""CREATE TRIGGER fail_save BEFORE INSERT ON experiments
                      BEGIN SELECT RAISE(ABORT, 'refuse experiment record'); END""")
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: dict(answer=answers()))
    before = api.traces(tmp_path)
    with pytest.raises(Problem):
        api.run_experiment(tmp_path, **request(tmp_path, planned))
    assert api.traces(tmp_path) == before and not saved(tmp_path)


def test_preview_limits_and_native_windows(tmp_path, planned, monkeypatch):
    packet = api.experiment_preview(tmp_path, **ref(planned))
    assert json.loads(packet["before"].split("\n\n")[-1])["instruction"] == ""
    assert packet["count"] == 2
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem, match="WSL"):
        api.run_experiment(tmp_path, **request(tmp_path, planned))
    for i in range(11):
        add(tmp_path, str(i))
    with pytest.raises(Problem, match="12"):
        api.experiment_preview(tmp_path, **ref(planned))
    assert api.experiment_preview(tmp_path, **ref(planned), scope="case")["count"] == 1


def test_timeout_on_candidate_never_saves_control_and_retry_reuses_names(tmp_path, planned, monkeypatch):
    params = request(tmp_path, planned, version="v" * 30)
    params.pop("model")
    calls = []

    def ask(*args, model, **kwargs):
        assert model is None
        calls.append(args[1])
        if len(calls) == 2:
            raise Problem("Timed out", "agent_failed")
        return dict(answer=answers())

    monkeypatch.setattr(agents, "ask", ask)
    before = api.traces(tmp_path)
    with pytest.raises(Problem, match="Timed out"):
        api.run_experiment(tmp_path, **params)
    assert not saved(tmp_path) and api.traces(tmp_path) == before
    success = api.run_experiment(tmp_path, **params)
    assert calls[:2] == calls[2:] and len(success["control"]) == 40
    assert saved(tmp_path)[0]["model"] is None
    with pytest.raises(Problem, match="already exists"):
        api.run_experiment(tmp_path, **params)
    assert len(calls) == 4 and len(saved(tmp_path)) == 1


def test_mixed_origin_and_oversized_control_do_not_fall_back_to_a_subset(tmp_path):
    api.example_traces(tmp_path)
    t = api.traces(tmp_path)[0]
    plan = api.plan_trace_change(tmp_path, **ref(t), kind="prompt", note=PROPOSED)
    extra = add(tmp_path, "X", t["version"])
    with pytest.raises(Problem, match="same origin"):
        api.experiment_preview(tmp_path, **ref(plan))
    assert "Task X" not in api.experiment_preview(tmp_path, **ref(plan), scope="case")["message"]
    # JSON escaping doubles the length of the repeated backslashes.
    extra = label(tmp_path, extra, prompt="\\" * 11000)
    new = api.plan_trace_change(tmp_path, **ref(extra), kind="prompt", note=PROPOSED)
    assert api.experiment_preview(tmp_path, **ref(new), scope="case")["count"] == 1
    with pytest.raises(Problem, match="too long"):
        api.experiment_preview(tmp_path, **ref(new), scope="case", current="z" * 2000)
