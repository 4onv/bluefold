"""Review and draft the next controlled experiment from verified practice answers."""

import subprocess

import pytest

from bluefold import api
from bluefold.engine import Problem, answers, tasks
from bluefold.engine.project import Project

from .conftest import write
from .test_training_comparison import ONE, TWO, finish


@pytest.fixture
def trial(place, new, monkeypatch):
    new()
    project = Project(place)
    finish(project, ONE, loss=1.4)
    write(project.folder(ONE) / "metrics.jsonl", [
        dict(step=step, evalLoss=value) for step, value in [(0, 2), (4, 1), (7, 1.2), (10, 1.4)]
    ])

    def refuse(*args, **kwargs):
        pytest.fail("Planning must never start training or spend the held-out set")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(tasks, "begin", refuse)
    monkeypatch.setattr(Project, "use_test", refuse)
    change = api.training_workflow(".", ONE)["trial"]
    assert change["setting"] == "maxSteps" and change["after"] == 4
    assert api.draft_training_trial(".", ONE, change["stamp"], True)["run"] == TWO
    return project


def test_one_click_follow_up_uses_original_baseline_and_rechecks_evidence(trial):
    finish(trial, TWO, matches=(0, 2, 3, 4), step=4)
    report = api.training_comparison(".", TWO, ONE)
    assert report["practice"]["fixed"] == 3 and report["practice"]["regressed"] == 1
    assert report["recommendation"]["action"] == "revise"
    assert report["recommendation"]["change"] == {"maxSteps": 7}
    follow = report["followUp"]
    assert follow["setting"] == "maxSteps" and follow["before"] == 10 and follow["after"] == 7
    args = dict(project=".", run=ONE, candidate=TWO, stamp=follow["stamp"])
    with pytest.raises(Problem, match="Review"):
        api.draft_training_trial(**args)
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(**args, approved=True, change={"maxSteps": 8})
    with pytest.raises(Problem, match="regressions"):
        api.record_training_review(".", TWO, report["stamp"], "advance", baseline=ONE)
    assert len(trial.runs()) == 2
    review = api.record_training_review(".", TWO, report["stamp"], "revise", baseline=ONE)["id"]
    assert api.training_review(".", review)["comparison"]["followUp"] == follow
    made = api.draft_training_trial(**args, approved=True)
    assert made["created"] and api.draft_training_trial(**args, approved=True) == dict(made, created=False)
    result = api.run(".", made["run"])
    assert result["state"] == "ready" and result["tag"] == f"trial/{ONE}/{follow['stamp']}"
    assert result["settings"] == api.run(".", ONE)["settings"] | {"maxSteps": 7}
    assert not trial.used() and not (trial.folder(made["run"]) / "questions/test.jsonl").exists()
    finish(trial, made["run"], matches=(0, 1, 2, 3), step=7)
    assert api.training_workflow(".", made["run"])["comparison"]["run"] == ONE
    verified = api.training_comparison(".", made["run"], ONE)
    assert verified["recommendation"]["action"] == "verify" and "followUp" not in verified
    path = answers.file_of(trial, TWO, "practice")
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(**args, approved=True)
    assert len(trial.runs()) == 3
    assert "followUp" not in api.training_review(".", review)["comparison"]


@pytest.mark.parametrize(("matches", "capped", "step", "action"), [
    ((0, 2, 3), (29,), 4, "incomplete"),
    ((0, 1), (), 4, "keep"),
    ((0,), (), 4, "keep"),
    ((0, 2, 3), (), 3, "revise"),
    ((0, 1, 2), (), 4, "verify"),
])
def test_no_interpolation_without_complete_mixed_results(trial, matches, capped, step, action):
    finish(trial, TWO, matches=matches, step=step, capped=capped)
    report = api.training_comparison(".", TWO, ONE)
    assert report["recommendation"]["action"] == action and "change" not in report["recommendation"]
    assert "followUp" not in report
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(".", ONE, report["stamp"], approved=True, candidate=TWO)
    assert len(trial.runs()) == 2


def test_follow_up_does_not_draft_from_remote_evidence(trial):
    finish(trial, TWO, matches=(0, 2, 3), step=4)
    report = api.training_comparison(".", TWO, ONE)
    with trial.lock():
        trial.add("sent", TWO, to="gpu")
    remote = api.training_comparison(".", TWO, ONE)
    assert "followUp" not in remote and remote["recommendation"]["change"] == {"maxSteps": 7}
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(".", ONE, report["followUp"]["stamp"], True, candidate=TWO)


def test_learning_rate_trial_is_bounded(place, new):
    new()
    project = Project(place)
    finish(project, ONE)
    stamp = api.training_workflow(".", ONE)["trialOptions"]["stamp"]
    api.draft_training_trial(".", ONE, stamp, True, {"learningRate": 0.0001})
    finish(project, TWO, matches=(0, 2, 3))
    report = api.training_comparison(".", TWO, ONE)
    assert report["followUp"]["setting"] == "learningRate" and report["followUp"]["after"] == 0.00014
    assert report["recommendation"]["change"] == {"learningRate": 0.00014}


def test_offline_follow_up_stays_simulated(monkeypatch):
    monkeypatch.setattr(Project, "events", lambda *a: pytest.fail("No project access"))
    original = api.training_comparison_example()
    assert original["recommendation"]["change"] == {"maxSteps": 90}
    example = api.training_comparison_example(steps=90)
    assert example["stamp"] != original["stamp"] and not example["comparable"]
    assert example["recommendation"]["action"] == "verify" and "followUp" not in example
    assert example["practice"]["after"] == 33 and example["practice"]["regressed"] == 0
    assert api.training_comparison_example("RF-030", steps=90)["outcome"] == "retained"
    with pytest.raises(Problem, match="simulated"):
        api.training_comparison_example(steps=75)


def test_released_test_invalidates_the_follow_up(trial):
    finish(trial, TWO, matches=(0, 2, 3), step=4)
    initial = api.training_comparison(".", TWO, ONE)
    with trial.lock():
        trial.add("test used", ONE, how="released", questions=["private test"])
    current = api.training_comparison(".", TWO, ONE)
    assert current["recommendation"]["action"] == "incomplete" and "followUp" not in current
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(".", ONE, initial["followUp"]["stamp"], True, candidate=TWO)


def test_no_interpolation_when_another_setting_changed(place, new):
    new()
    project = Project(place)
    finish(project, ONE)
    new("--batch", 2, "--learning-rate", 0.0001)
    finish(project, TWO, matches=(0, 2, 3))
    report = api.training_comparison(".", TWO, ONE)
    assert {item["key"] for item in report["changes"]} == {"batch", "learningRate"}
    assert report["practice"]["regressed"] and report["practice"]["fixed"]
    assert report["recommendation"]["action"] == "revise" and "change" not in report["recommendation"]
    assert "followUp" not in report
