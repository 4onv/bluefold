"""All drafts are prepared from synthetic terminal jobs. No training or agent."""

import json
import subprocess

import pytest

from bluefold import api, training_trial
from bluefold.engine import Problem, job, tasks
from bluefold.engine.project import Project

RUN = "run-0001"


@pytest.fixture
def source(new, place, monkeypatch):
    new("--system", "Answer in one word.")
    p = Project(place)
    with p.lock():
        p.add("ended", RUN, state="failed", endedBy="out_of_memory", step=2)

    def fail(*args, **kwargs):
        pytest.fail("Drafting must not launch a process or task")

    monkeypatch.setattr(subprocess, "Popen", fail)
    monkeypatch.setattr(tasks, "begin", fail)
    monkeypatch.setattr(api, "start", fail)
    return p


def workflow(monkeypatch, change):
    """Stub only the diagnostics. The API re-reads the job each time."""
    def inspect(project, run):
        finding = dict(code="recommendation", change=change)
        return {"trial": training_trial.offer(project, api.run(project, run), [finding])}

    monkeypatch.setattr(api, "training_workflow", inspect, raising=False)
    return inspect(".", RUN)["trial"]


@pytest.mark.parametrize("change", [{"batch": 2}, {"learningRate": 1e-5}, {"maxSteps": 5}])
def test_one_change_without_starting_or_releasing_test(source, monkeypatch, change):
    before = api.run(".", RUN)
    source_job = (source.folder(RUN) / "job.json").read_bytes()
    trial = workflow(monkeypatch, change)
    key = next(iter(change))
    assert trial["setting"] == key and trial["before"] == before["settings"][key]
    assert trial["after"] == change[key]
    with pytest.raises(Problem):
        training_trial.draft(".", RUN, trial["stamp"])
    result = training_trial.draft(".", RUN, trial["stamp"], approved=True)
    assert result == {"run": "run-0002", "created": True}
    repeat = training_trial.draft(".", RUN, trial["stamp"], approved=True)
    assert repeat == dict(result, created=False)
    assert len(source.runs()) == 2
    assert api.run(".", RUN) == before
    assert (source.folder(RUN) / "job.json").read_bytes() == source_job
    new = api.run(".", result["run"])
    assert new["state"] == "ready" and new["tag"] == f"trial/{RUN}/{trial['stamp']}"
    assert new["settings"] == before["settings"] | change
    for field in ("set", "testSet", "model", "revision", "device", "method", "tool", "rows"):
        assert new[field] == before[field]
    folder = source.folder(new["run"])
    spec = job.verify(folder, source.made(new["run"])["jobSha"])
    assert spec["systemPrompt"] == "Answer in one word."
    assert spec["seed"] == before["settings"]["seed"]
    assert spec["limits"][key] == change[key]
    assert not (folder / "questions/test.jsonl").exists()
    assert not (folder / "status.json").exists()
    assert not source.used()


def test_unavailable_sources_and_invalid_recommendations(source):
    row = api.run(".", RUN)
    good = dict(change=dict(batch=2))
    for patch in (dict(computer="server"), dict(origin="imported"), dict(exported=True), dict(state="running"),
                  dict(state="ready"), dict(state="unknown"), dict(toolVersion="old")):
        assert training_trial.offer(".", row | patch, [good]) is None
    invalid = [dict(change=change) for change in (
        None, {}, {"seed": 100}, {"batch": 0}, {"batch": True}, {"maxSteps": 10}, {"batch": 1.5},
        {"learningRate": float("inf")}, {"learningRate": float("nan")}, {"learningRate": 1e-5, "batch": 1},
    )]
    assert training_trial.offer(".", row, invalid) is None
    assert training_trial.offer(".", row, invalid + [good])["after"] == 2


def test_stale_change_and_remote_guard(source, monkeypatch):
    change = {"batch": 2}
    trial = workflow(monkeypatch, change)
    change["batch"] = 1
    with pytest.raises(Problem, match="changed"):
        training_trial.draft(".", RUN, trial["stamp"], approved=True)
    with source.lock():
        source.add("sent", RUN, to="server")
    monkeypatch.setattr(api, "training_workflow", lambda *args: pytest.fail("Must reject a remote draft first"))
    with pytest.raises(Problem, match="local"):
        training_trial.draft(".", RUN, trial["stamp"], approved=True)
    assert len(source.runs()) == 1


@pytest.mark.parametrize("target", ["job.json", "config.yaml", "data"])
def test_changed_files_block_draft(source, monkeypatch, target):
    trial = workflow(monkeypatch, {"batch": 2})
    if target == "data":
        path = source.root / "data" / source.made(RUN)["set"] / "train.jsonl"
        lines = path.read_text().splitlines()
        lines[0] = json.dumps(dict(json.loads(lines[0]), response="changed"))
        path.write_text("\n".join(lines) + "\n")
    else:
        path = source.folder(RUN) / target
        path.write_text(path.read_text() + "\n")
    with pytest.raises(Problem, match="changed"):
        training_trial.draft(".", RUN, trial["stamp"], approved=True)
    assert len(source.runs()) == 1


def test_dpo_keeps_pairs_template_seed_and_limits(place, monkeypatch):
    from .conftest import REVISION, write

    for part in ("train", "practice"):
        write(place / f"{part}.jsonl", [
            dict(prompt=f"{part} {i}", chosen="yes", rejected="no") for i in range(12)
        ])
    api.create_run(".", "train.jsonl", "practice.jsonl", method="dpo", model_dir=place / "models--some--model/snapshots" / REVISION,
                   settings=dict(seed=7, evalEvery=2, timeLimitMinutes=11, maxSteps=9, answersAtOnce=2))
    p = Project(place)
    with p.lock():
        p.add("ended", RUN, state="finished", endedBy="done", step=9)
    change = {"maxSteps": 4}
    trial = workflow(monkeypatch, change)
    original = api.run(".", RUN)
    result = training_trial.draft(".", RUN, trial["stamp"], approved=True)
    drafted = api.run(".", result["run"])
    assert drafted["settings"] == original["settings"] | change
    assert drafted["set"] == original["set"] and not p.has_test(drafted["run"])
    for item in ("data/train.jsonl", "data/validation.jsonl", "chat_template.jinja"):
        assert (p.folder(drafted["run"]) / item).read_bytes() == (p.folder(RUN) / item).read_bytes()


def test_api_recomputes_real_failure_before_drafting(source):
    trial = api.training_workflow(".", RUN)["trial"]
    assert (trial["setting"], trial["before"], trial["after"]) == ("batch", 4, 2)
    with source.lock():
        source.add("ended", RUN, state="failed", endedBy="not_a_number", step=2)
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(".", RUN, trial["stamp"], True)
    trial = api.training_workflow(".", RUN)["trial"]
    assert trial["setting"] == "learningRate"
    result = api.draft_training_trial(".", RUN, trial["stamp"], True)
    assert api.run(".", result["run"])["state"] == "ready"


def test_api_compares_only_after_controlled_run_finishes(new, place):
    from .conftest import write

    new()
    p = Project(place)
    with p.lock():
        p.add("ended", RUN, state="finished", endedBy="done", step=10, practiceLossAfter=1.4)
    write(p.folder(RUN) / "metrics.jsonl", [
        dict(step=step, evalLoss=value) for step, value in [(0, 2), (4, 1), (7, 1.2), (10, 1.4)]
    ])
    trial = api.training_workflow(".", RUN)["trial"]
    assert trial["setting"] == "maxSteps" and trial["after"] == 4
    child = api.draft_training_trial(".", RUN, trial["stamp"], approved=True)["run"]
    assert api.training_workflow(".", child)["comparison"] is None
    with p.lock():
        p.add("ended", child, state="finished", endedBy="done", step=4, practiceLossAfter=1.1)
    comparison = api.training_workflow(".", child)["comparison"]
    assert comparison["run"] == RUN and comparison["setting"] == "maxSteps"
    assert [r["practiceLossAfter"] for r in comparison["scores"]] == [1.4, 1.1]


def test_manual_trial_binds_one_setting_to_the_local_job(source):
    report = api.training_workflow(".", RUN)
    options = report["trialOptions"]
    original = api.run(".", RUN)
    assert options["values"] == {k: original["settings"][k] for k in ("batch", "learningRate", "maxSteps")}
    stamp = options["stamp"]
    with pytest.raises(Problem, match="Review"):
        api.draft_training_trial(".", RUN, stamp, change={"batch": 2})
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(".", RUN, "other", True, {"batch": 2})
    for change in ({}, {"batch": 0}, {"learningRate": -1}, {"maxSteps": 2.5}, {"seed": 8},
                   {"maxSteps": options["values"]["maxSteps"]}, {"batch": 1, "maxSteps": 5}):
        with pytest.raises(Problem, match="exactly one"):
            api.draft_training_trial(".", RUN, stamp, True, change)
    assert len(source.runs()) == 1
    for key, value in (("batch", 2), ("learningRate", 0.00003), ("maxSteps", 6)):
        change = {key: value}
        result = api.draft_training_trial(".", RUN, stamp, True, change)
        assert result["created"]
        assert api.draft_training_trial(".", RUN, stamp, True, change) == dict(result, created=False)
        row = api.run(".", result["run"])
        assert row["settings"] == original["settings"] | change
        assert row["state"] == "ready" and row["tag"].startswith(f"trial/{RUN}/")
        assert row["set"] == original["set"] and row["testSet"] == original["testSet"]
    assert len(source.runs()) == 4 and not source.used()
