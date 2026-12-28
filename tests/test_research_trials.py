"""Only the two approved prompts leave the machine. Each pair and its status commit together."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from bluefold import agents, api, diagnosis, platforms, traces
from bluefold.engine import Problem
from bluefold.research_trials import (
    research_trial_preview,
    research_trials,
    run_research_trials,
    stop_research_trials,
)

from .test_experiments import CURRENT, PROPOSED, add, answers, saved
from .test_traces import label, ref

live_runner = pytest.mark.skipif(os.name == "nt", reason="Native Windows only reads history. WSL hosts the trial runner.")


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("No agent discovery expected"))
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unapproved request"))
    label(tmp_path, add(tmp_path, "A"), prompt="Task A", expected="PRIVATE_GOLD_A", actual="PRIVATE_GOLD_A")
    return api.plan_trace_change(tmp_path, **ref(add(tmp_path, "B")), kind="prompt", note=PROPOSED, target="PRIVATE_TARGET")


def options(plan):
    return dict(**ref(plan), version="Fix retries", agent="chosen", model="small", effort="low", current=CURRENT, max_trials=3)


def approval(project, plan, **changes):
    supplied = options(plan) | changes
    preview = research_trial_preview(project, **supplied)
    return supplied | dict(stamp=preview["stamp"], preview=preview["message"])


def good():
    return dict(answer=answers("PRIVATE_GOLD_A", "PRIVATE_GOLD_B"))


@live_runner
def test_bound_is_hard_and_every_saved_pair_can_be_verified(tmp_path, plan, monkeypatch):
    source = plan["id"]
    assert not research_trials(tmp_path, source)
    packet = research_trial_preview(tmp_path, **options(plan))
    assert packet["count"] == 2 and packet["maxCalls"] == 6
    assert packet["versions"] == ["Fix retries #1", "Fix retries #2", "Fix retries #3"]
    assert packet["instruction"] == PROPOSED and packet["baseline"] == plan["version"]
    assert packet["before"] in packet["message"] and packet["after"] in packet["message"]
    assert "PRIVATE_" not in packet["message"]
    calls = []

    def ask(agent, message, schema, *, model, effort, role, use, keep_out):
        assert (agent, model, effort, role, use) == ("chosen", "small", "low", diagnosis.ROLE, "trial")
        assert tmp_path in keep_out and schema == diagnosis.TRIAL_SCHEMA
        run, = research_trials(tmp_path, source)
        assert run["status"] == "running" and run["calls"] == len(calls) + 1
        assert len(saved(tmp_path)) == len(run["trials"]) == len(calls) // 2
        calls.append(message)
        return good() if len(calls) % 2 == 0 else dict(answer=answers("PRIVATE_GOLD_A", "wrong"))

    monkeypatch.setattr(agents, "ask", ask)
    result = run_research_trials(tmp_path, **approval(tmp_path, plan))
    assert calls == [packet["before"], packet["after"]] * 3
    assert result["status"] == "completed" and result["calls"] == 6 and len(result["trials"]) == 3
    assert research_trials(tmp_path, source) == [result]
    assert research_trials(tmp_path / "other", source) == []
    assert api.trace(tmp_path, source) == plan
    assert {t["id"] for t in api.prompt_experiments(tmp_path, source)} == {r["experimentId"] for r in result["trials"]}
    for version, trial in zip(packet["versions"], result["trials"], strict=True):
        assert trial["version"] == version and trial["scored"] == 2
        assert trial["candidatePass"] == 2 and trial["controlPass"] == trial["fixed"] == 1
        assert trial["unknown"] == trial["regressed"] == trial["baselineRegressed"] == 0
        assert not trial["regressions"]
        record = api.experiment_result(tmp_path, trial["experimentId"])
        assert record["canVerify"] and record["version"] == version
        assert record["instruction"] == PROPOSED and record["current"] == CURRENT
        assert record["rows"][1]["candidate"]["id"] == trial["candidateId"]
    assert all(word not in json.dumps(result) for word in ("PRIVATE_", PROPOSED, "Task A", "Task B"))
    api.remove_trace(tmp_path, **ref(plan))
    assert not research_trials(tmp_path, source)


@pytest.mark.parametrize("changes", [
    dict(max_trials=0), dict(max_trials=True), dict(max_trials=6), dict(max_trials=1.5),
    dict(version="x" * 27), dict(version=""), dict(agent="fixed"), dict(model="--option"),
    dict(effort="custom"), dict(revision=True), dict(current=PROPOSED),
])
def test_invalid_bounds_and_settings_are_never_sent(tmp_path, plan, changes):
    with pytest.raises(Problem):
        research_trial_preview(tmp_path, **(options(plan) | changes))
    assert not research_trials(tmp_path, plan["id"])


def test_approval_covers_agent_budget_versions_and_full_suite(tmp_path, plan):
    request = approval(tmp_path, plan)
    for change in (dict(max_trials=1), dict(agent="another"), dict(effort=None), dict(model="other"),
                   dict(current="different"), dict(version="x"), dict(stamp=""), dict(preview="")):
        with pytest.raises(Problem, match="changed"):
            run_research_trials(tmp_path, **(request | change))
    add(tmp_path, "C")
    with pytest.raises(Problem, match="changed"):
        run_research_trials(tmp_path, **request)
    add(tmp_path, "D", "Fix retries #3 (control)")
    with pytest.raises(Problem, match="prefix"):
        research_trial_preview(tmp_path, **options(plan))
    assert not research_trials(tmp_path, plan["id"])


@pytest.mark.parametrize("control,baseline", [(True, False), (True, True), (False, True)])
def test_regression_stops_even_when_total_did_not_fall(tmp_path, plan, monkeypatch, control, baseline):
    # A passed in the recorded baseline. B failed. Compare to the fresh control too.
    calls = []

    def ask(*args, **kwargs):
        calls.append(1)
        return dict(answer=answers("PRIVATE_GOLD_A" if control else "wrong", "PRIVATE_GOLD_B" if not baseline else "wrong")
                    if len(calls) == 1 else answers("wrong" if baseline else "PRIVATE_GOLD_A", "PRIVATE_GOLD_B" if baseline else "wrong"))

    monkeypatch.setattr(agents, "ask", ask)
    result = run_research_trials(tmp_path, **approval(tmp_path, plan))
    assert result["status"] == "regression" and result["calls"] == len(calls) == 2
    trial, = result["trials"]
    regression, = trial["regressions"]
    assert regression["baseline"] is baseline and regression["control"] is control
    assert trial["baselineRegressed"] == int(baseline) and trial["regressed"] == int(control)
    assert regression["name"] == api.trace(tmp_path, regression["id"])["name"] == ("PRIVATE_NAME_A" if baseline else "PRIVATE_NAME_B")
    assert research_trials(tmp_path, plan["id"]) == [result]


def test_missing_external_check_stops_the_next_trial(tmp_path, plan, monkeypatch):
    with traces.store(tmp_path, writing=True) as db:
        original = traces.read(db, plan["id"])
        original["verdict"] = "pass"
        plan = traces.persist(db, original)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: good())
    result = run_research_trials(tmp_path, **approval(tmp_path, plan))
    assert result["status"] == "unknown" and result["calls"] == 2
    assert result["trials"][0]["unknown"] == 1


@live_runner
@pytest.mark.parametrize("when", [1, 2, 3, 4])
def test_manual_stop_never_commits_an_unfinished_pair(tmp_path, plan, monkeypatch, when):
    calls = []

    def ask(*args, **kwargs):
        calls.append(1)
        if len(calls) == when:
            active, = research_trials(tmp_path, plan["id"])
            assert stop_research_trials(tmp_path, active["id"])["status"] == "stopping"
        return good()

    monkeypatch.setattr(agents, "ask", ask)
    result = run_research_trials(tmp_path, **approval(tmp_path, plan))
    assert result["status"] == "stopped" and result["calls"] == len(calls) == when
    assert len(result["trials"]) == len(saved(tmp_path)) == (when - 1) // 2
    assert stop_research_trials(tmp_path, result["id"]) == result


@pytest.mark.parametrize("when", [1, 2, 3])
@pytest.mark.parametrize("reason", ["suite", "plan", "agent", "reply"])
def test_stale_inputs_or_failed_provider_never_start_another_call(tmp_path, plan, monkeypatch, when, reason):
    calls = []

    def ask(*args, **kwargs):
        calls.append(1)
        if len(calls) == when:
            if reason == "suite":
                add(tmp_path, "another")
            if reason == "plan":
                api.plan_trace_change(tmp_path, **ref(plan), kind="prompt", note="Changed")
            if reason == "reply":
                return dict(answer=dict(answers=[]))
            if reason == "agent":
                raise Problem("PRIVATE_PROVIDER_DIAGNOSTICS", "agent_failed")
        return good()

    monkeypatch.setattr(agents, "ask", ask)
    request = approval(tmp_path, plan)
    result = run_research_trials(tmp_path, **request)
    assert result["status"] == "error" and result["error"] and result["calls"] == len(calls) == when
    assert len(result["trials"]) == len(saved(tmp_path)) == (when - 1) // 2
    assert research_trials(tmp_path, plan["id"]) == [result]
    assert "PRIVATE_PROVIDER_DIAGNOSTICS" not in json.dumps(result)
    with pytest.raises(Problem):
        run_research_trials(tmp_path, **request)
    assert len(calls) == when


@live_runner
def test_one_live_batch_per_project_and_no_automatic_resume(tmp_path, plan, monkeypatch):
    ready, resume = Event(), Event()

    def ask(*args, **kwargs):
        ready.set()
        assert resume.wait(timeout=5)
        raise KeyboardInterrupt

    monkeypatch.setattr(agents, "ask", ask)
    request = approval(tmp_path, plan)
    # Opening a project must never follow an untrusted lock name, even for creation.
    target = tmp_path / "outside project"
    (tmp_path / "eval" / ".research-trials.lock").symlink_to(target)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(run_research_trials, tmp_path, **request)
        try:
            assert ready.wait(timeout=5)
            # A second profile has its own agents but must see the same project lock.
            with monkeypatch.context() as profile:
                profile.setenv("BLUEFOLD_HOME", str(tmp_path / "different profile"))
                assert research_trials(tmp_path, plan["id"])[0]["status"] == "running"
                with pytest.raises(Problem, match="already active"):
                    run_research_trials(tmp_path, **approval(tmp_path, plan, version="another"))
        finally:
            resume.set()
        with pytest.raises(KeyboardInterrupt):
            pending.result()
    run, = research_trials(tmp_path, plan["id"])
    assert run["status"] == "interrupted" and run["calls"] == 1 and not run["trials"]
    with pytest.raises(Problem, match="changed"):
        run_research_trials(tmp_path, **request)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: good())
    completed = run_research_trials(tmp_path, **approval(tmp_path, plan, max_trials=1))
    assert research_trials(tmp_path, plan["id"]) == [completed, run]
    assert not target.exists()


def test_history_never_links_a_reused_version_or_an_edited_suite(tmp_path, plan, monkeypatch):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: good())
    run = run_research_trials(tmp_path, **approval(tmp_path, plan, max_trials=1))
    trial, = run["trials"]
    assert "stale" not in trial
    add(tmp_path, "new baseline case")
    assert research_trials(tmp_path, plan["id"])[0]["trials"][0]["stale"] == "baseline"
    api.remove_trace(tmp_path, **ref(api.trace(tmp_path, trial["candidateId"])))
    add(tmp_path, "B", trial["version"])
    assert research_trials(tmp_path, plan["id"])[0]["trials"][0]["stale"] == "answers"
