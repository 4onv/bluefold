"""The workflow uses local scalar evidence only. No GPU, network or real agent."""
import json

import pytest

from bluefold import api, computers
from bluefold.engine import Problem, tasks
from bluefold.engine.files import write_json
from bluefold.engine.project import Project

from .conftest import write

SECRET = "SENSITIVE_NAME"


def example(path):
    path.mkdir()
    (path / "train.py").write_text(f"""
from trl import SFTConfig
from peft import LoraConfig
cfg = SFTConfig(max_steps=120, learning_rate=2e-4)
lora = LoraConfig(r=16)
raise Exception("{SECRET}")
""")
    write(path / "metrics.jsonl", [dict(step=i * 30, eval_loss=value, loss=2 - i * 0.25, **{SECRET: i})
                                     for i, value in enumerate([2.3, 1.45, 1.07, 1.12, 1.26])])


def test_offline_example_and_live_training(place):
    fake = api.training_log(example=True)
    assert fake["workflow"]["findings"][0]["change"] == {"maxSteps": 60}
    assert fake["workflow"]["review"] is None and fake["path"] == ""
    example(place / SECRET)
    flow = api.training_log(SECRET, tags=["loss"])["workflow"]
    assert flow["recipe"]["method"] == "SFT" and flow["recipe"]["settings"]["learningRate"] == 2e-4
    assert flow["trial"] is None and flow["findings"][0]["change"] == {"maxSteps": 60}
    experiment = flow["experiment"]
    assert experiment["before"] == 120 and experiment["after"] == 60 and experiment["setting"] == "maxSteps"
    assert experiment["fixed"]["learningRate"] == 2e-4 and "maxSteps" not in experiment["fixed"]
    assert "no regressions" in experiment["check"]
    assert SECRET not in json.dumps(flow) and str(place) not in json.dumps(flow)
    with (place / SECRET / "metrics.jsonl").open("a") as stream:
        stream.write('{"step":150,"loss":0.4}\n{"step":')
    latest = api.training_log(SECRET)["workflow"]
    assert latest["step"] == 150 and latest["review"]["stamp"] != flow["review"]["stamp"]
    assert all(not f["change"] for f in latest["findings"]) and latest["experiment"] is None


def test_no_metrics_yet_or_no_finite_points(place):
    recipe = place / "train.py"
    recipe.write_text('from trl import GRPOTrainer\nGRPOTrainer()\nraise RuntimeError("not imported")')
    assert api.training_log(str(recipe))["workflow"]["recipe"]["method"] == "GRPO"
    assert not api.training_log(str(place))["runs"]
    log = place / "metrics.jsonl"
    log.write_text('{"step":42,"loss":"NaN"}\n')
    result = api.training_log(str(log))
    assert result["workflow"]["findings"][0]["code"] == "not_a_number"
    assert not result["series"] and not result["runs"]
    with pytest.raises(Problem):
        api.training_log(str(place / "missing"))
    target = place / "weights.bin"
    target.write_bytes(b"weights")
    with pytest.raises(Problem):
        api.training_log(str(target))


def test_runs_are_independent_and_analysis_precedes_chart_sampling(place):
    example(place / "first")
    folder = place / "second"
    folder.mkdir()
    write(folder / "metrics.jsonl", [dict(step=i, reward=i, kl=i / 2000) for i in range(1234)])
    result = api.training_log(str(place), run="second")
    assert result["focus"] == "second" and len(result["runs"]) == 2
    assert result["workflow"]["recipe"]["method"] is None
    assert len(result["series"]["reward"]["second"]) <= 400
    assert result["workflow"]["metrics"][0]["count"] == 1234
    assert api.training_log(str(place), run="first")["workflow"]["recipe"]["method"] == "SFT"
    with pytest.raises(Problem):
        api.training_log(str(place), run="../other")


def test_agent_gets_only_reviewed_snapshot(place, planner):
    example(place / SECRET)
    source = str(place / SECRET)
    packet = api.training_log(source)["workflow"]["review"]
    kwargs = dict(run=SECRET, path=source, stamp=packet["stamp"], agent="planner")
    with pytest.raises(Problem):
        api.review_training(**kwargs)
    with pytest.raises(Problem):
        api.review_training(**dict(kwargs, stamp="old"), approved=True)
    assert not planner.prompts()
    answer = dict(observation="Validation rose after step 60.", hypothesis="Late steps may be less useful.",
                  experiment="Try fewer steps.", check="Compare practice answers.")
    planner.plan(answer)
    assert api.review_training(**kwargs, approved=True) == answer
    assert packet["message"] in planner.prompts()[0]
    assert SECRET not in planner.prompts()[0] and source not in planner.prompts()[0]


def test_remote_snapshot_does_not_resume_or_read_private_rows(place, new, monkeypatch):
    new("--system", SECRET)
    p = Project(place)
    run = "run-0001"
    with p.lock():
        p.add("sent", run, to=SECRET)
        p.add("answered", run, part="test", matches=984, rows=985)
    mirror = tasks.place(computers.id_of(p, run))
    write_json(mirror / "live.json", dict(state="running", step=6, reason=SECRET))
    write(mirror / "metrics.jsonl", [dict(step=3, loss=1.2), dict(step=6, loss=1.0)])
    monkeypatch.setattr(computers, "going", lambda *a: pytest.fail("Do not resume SSH"))
    monkeypatch.setattr(Project, "part", lambda *a: pytest.fail("Do not read training rows"))
    report = api.training_workflow(str(place), run)
    assert report["remote"] and report["step"] == 6 and report["state"] == "running"
    assert report["trial"] is None and report["data"] == {"train": 40, "practice": 30}
    assert SECRET not in json.dumps(report) and "984" not in report["review"]["message"]
    assert "test" not in report["data"]
    write_json(mirror / "live.json", dict(state="finished", step=10))
    write(mirror / "metrics.jsonl", [dict(step=step, evalLoss=loss) for step, loss in ((2, 2), (4, 1), (7, 1.2), (10, 1.4))])
    report = api.training_workflow(str(place), run)
    assert report["experiment"]["after"] == 4 and report["experiment"]["setting"] == "maxSteps"
    assert report["trial"] is None and report["trialOptions"] is None


def test_replay_only_uses_observations_so_far():
    result = api.training_log(example=True)
    shots = result["snapshots"]
    assert len(shots) == 13 and shots[-1] == result["workflow"]
    for index, snapshot in enumerate(shots):
        assert snapshot["step"] == index * 10
        assert all(m["lastStep"] <= snapshot["step"] for m in snapshot["metrics"])
        assert snapshot["review"] is None and snapshot["trial"] is None
    assert not any(f["change"] for s in shots[:-1] for f in s["findings"])
    assert all(s["experiment"] is None for s in shots[:-1])
    assert shots[-1]["experiment"]["after"] == 60


def test_project_recipe_is_a_separate_hint(place):
    (place / "train.py").write_text("from trl import SFTConfig\nSFTConfig(max_steps=120)")
    output = place / "outputs"
    output.mkdir()
    write(output / "metrics.jsonl", [dict(step=i * 30, eval_loss=v) for i, v in enumerate([2.3, 1.45, 1.07, 1.12, 1.26])])
    report = api.training_log(str(place))["workflow"]
    assert report["projectHint"] == "TRL · SFT"
    assert report["recipe"]["method"] is None and not report["recipe"]["settings"]
    assert not any(f["change"] for f in report["findings"])
    assert "SFT" not in report["review"]["message"]
