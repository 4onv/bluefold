"""Synthetic jobs, real draft creation. The only agent used here is a test stub."""

import json

import pytest

from bluefold import api
from bluefold.engine import Problem
from bluefold.engine.files import lines, write
from bluefold.engine.project import Project

RUN = "run-0001"


@pytest.fixture
def baseline(new, place):
    new("--system", "PRIVATE_TRAINING_PROMPT")
    p = Project(place)
    steps = api.run(".", RUN)["settings"]["maxSteps"]
    with p.lock():
        p.add("ended", RUN, state="finished", endedBy="done", step=steps)
    write(p.folder(RUN) / "metrics.jsonl", lines([dict(step=i, loss=2/i) for i in (1, 2, 3)]))
    return p


def test_plan_prevents_duplicate_work_and_rejects_stale_or_unreviewed_sweeps(baseline):
    options = dict(project=".", run=RUN, setting="batch", values=[2, 2, 4, 8])
    before = api.run(".", RUN)
    plan = api.training_sweep(**options)
    assert [r["after"] for r in plan["candidates"]] == [2, 8]
    assert plan["excluded"] == [dict(run=RUN, value=4, setting="batch")]
    assert len(baseline.runs()) == 1
    for invalid in ([], [0], [True], [1, 1], [1, 3], [1, 2.0]):
        with pytest.raises(Problem):
            api.draft_training_sweep(**options, stamp=plan["stamp"], choices=invalid, approved=True)
    request = dict(options, stamp=plan["stamp"], choices=[2, 1])
    with pytest.raises(Problem, match="approve"):
        api.draft_training_sweep(**request)
    with pytest.raises(Problem, match="changed"):
        api.draft_training_sweep(**request, goal="memory", approved=True)
    assert len(baseline.runs()) == 1
    made = api.draft_training_sweep(**request, approved=True)
    assert not made["error"] and len(made["drafts"]) == 2
    for result, n in zip(made["drafts"], (8, 2), strict=True):
        trial = api.run(".", result["run"])
        assert trial["state"] == "ready" and trial["settings"] == dict(before["settings"], batch=n)
        assert trial["set"] == before["set"]
    assert not api.training_sweep(**options)["candidates"]
    with pytest.raises(Problem, match="changed"):
        api.draft_training_sweep(**request, approved=True)


@pytest.mark.parametrize("values", [[], [0], [None], ["8"], [True], [1.5], [5000], list(range(1, 10))])
def test_invalid_candidates(baseline, values):
    with pytest.raises(Problem):
        api.training_sweep(".", RUN, "batch", values)


def test_no_prompts_or_identifiers_and_agent_cannot_inject_an_action(baseline, planner):
    plan = api.training_sweep(".", RUN)
    request = dict(project=".", run=RUN, agent="planner", stamp=plan["stamp"])
    assert "PRIVATE" not in plan["message"] and RUN not in plan["message"] and "testSet" not in plan["message"]
    with pytest.raises(Problem):
        api.recommend_training_trial(**request)
    with pytest.raises(Problem):
        api.recommend_training_trial(**request, goal="speed", approved=True)
    assert not planner.prompts()
    suggestion = dict(choice=1, observation="Loss declined.", hypothesis="The schedule may be long.",
                      check="Compare practice answers.", stop="Reject any regressions.")
    planner.plan(suggestion, dict(suggestion, choice=99), dict(suggestion, choice=0))
    assert api.recommend_training_trial(**request, approved=True) == suggestion
    assert plan["message"] in planner.prompts()[0]
    with pytest.raises(Problem):
        api.recommend_training_trial(**request, approved=True)
    assert api.recommend_training_trial(**request, approved=True)["choice"] == 0
    assert len(baseline.runs()) == 1
    write(baseline.folder(RUN) / "metrics.jsonl", json.dumps(dict(step=5, loss=10)) + "\n")
    with pytest.raises(Problem, match="changed"):
        api.draft_training_sweep(".", RUN, plan["stamp"], [1], approved=True)
    assert len(baseline.runs()) == 1


def test_different_system_prompt_and_template_do_not_reserve_a_setting(baseline, new):
    new("--batch", 2, "--system", "different prompt")
    template = baseline.root / "different.jinja"
    template.write_text("New template {{ messages }}")
    new("--batch", 8, "--system", "PRIVATE_TRAINING_PROMPT", "--chat-template", str(template))
    assert not api.training_optimization(".", RUN)["attempts"]
    plan = api.training_sweep(".", RUN, setting="batch", values=[2, 8])
    assert [r["after"] for r in plan["candidates"]] == [2, 8]
    assert not plan["attempts"]
