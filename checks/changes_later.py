"""Checks with the real tools and the real 135M model. One training run at a time.

python checks/changes_later.py --model-dir FOLDER [name ...]     names: later limit seeds

`seeds` trains the sample with TRL and MLX-LM and three start values each, about six minutes. Needs both tools installed.
"""

import argparse
import os
import tempfile
import time
from pathlib import Path

import quiet

from bluefold.engine import Problem, api

SAMPLE = Path(api.__file__).parent / "samples"
SYSTEM = "Reply with one word, the team for this message: BILLING, SHIPPING, ACCOUNT, PRODUCT or SALES."


def done(task):
    while (task := api.task(task["id"], 5))["state"] in ("waiting", "running"):
        pass
    assert task["state"] == "done", task
    return task["result"]


def new(test=None, **settings):
    options = {k: settings.pop(k) for k in ("tool", "tag") if k in settings}
    settings = {"maxSteps": 40, "learningRate": 0.001, "maxNewTokens": 8, "maxLength": 256} | settings
    return api.create_run(WORK, SAMPLE / "train.jsonl", SAMPLE / "practice.jsonl", test, model_dir=MODEL, system=SYSTEM, settings=settings, **options)["run"]


def train(run):
    quiet.wait()
    api.start(WORK, run)
    while (row := api.run(WORK, run))["state"] not in ("finished", "failed", "stopped"):
        time.sleep(0.3)
    return row


def refused(call, code):
    try:
        call()
    except Problem as e:
        assert e.code == code, e.as_dict()
        return str(e)
    raise AssertionError("it was not refused")


def later():
    """A run without test questions, trained, given them, released, and answered by both sides."""
    run = new(tool="mlx-lm", tag="later")
    row = train(run)
    assert row["state"] == "finished" and row["rows"]["test"] == 0, row
    done(api.answer(WORK, run))
    text = refused(lambda: api.set_test(WORK, run, SAMPLE / "train.jsonl"), "bad_input")
    api.set_test(WORK, run, SAMPLE / "test.jsonl")
    refused(lambda: api.answer(WORK, run, "test", base=True), "test_questions")
    api.release(WORK, run)
    after, before = done(api.answer(WORK, run, "test")), done(api.answer(WORK, run, "test", base=True))
    one = api.answers(WORK, run, "test", base=True)[0]
    assert one["ms"] > 0 and one["inputTokens"] > 10, one
    assert new(tool="trl", tag="later") == run
    return f"{text} | test {before['matches']} before, {after['matches']} after, of {after['rows']}; one answer {one['ms']} ms, {one['inputTokens']} tokens in"


def limit():
    """It says so early, the limit can be moved, and the reason names the limit that ended it."""
    run = new(tool="mlx-lm", maxSteps=2000, timeLimitMinutes=1)
    quiet.wait()
    api.start(WORK, run)
    while not (row := api.run(WORK, run))["warnings"]:
        assert row["state"] in ("waiting", "running"), row
        time.sleep(0.3)
    said, step = row["warnings"][0], row["step"]
    api.set_time_limit(WORK, run, 600)
    time.sleep(2)
    assert not api.run(WORK, run)["warnings"]
    api.set_time_limit(WORK, run, 0.1)
    while (row := api.run(WORK, run))["state"] == "running":
        time.sleep(0.3)
    assert row["endedBy"] == "time_limit", row
    return f"at step {step}: {said} Then: {row['reason']}"


def seeds():
    """Every run in a project of its own, because test questions work once in a project."""
    global WORK
    found, first = {}, WORK
    for tool in ("trl", "mlx-lm"):
        for seed in (42, 1, 2):
            WORK = f"{first}/{tool}-{seed}"
            run = new(SAMPLE / "test.jsonl", tool=tool, seed=seed)
            row = train(run)
            assert row["state"] == "finished" and row["step"] == 40, row
            rows = api.metrics(WORK, run)["rows"]
            assert [r["step"] for r in rows if "loss" in r] == list(range(1, 41)), rows
            assert [r["step"] for r in rows if "evalLoss" in r] == list(range(0, 41, 4)), rows
            practice = done(api.answer(WORK, run))["matches"]
            api.release(WORK, run)
            test = done(api.answer(WORK, run, "test"))["matches"]
            found[f"{tool} {seed}"] = dict(practice=practice, test=test, loss=round(row["practiceLossAfter"], 3), seconds=round(max(r["seconds"] for r in rows)))
            print("  ", tool, seed, found[f"{tool} {seed}"], flush=True)
    WORK = first
    return "right answers out of 40 above"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("names", nargs="*")
    a = p.parse_args()
    MODEL = a.model_dir.absolute()
    WORK = tempfile.mkdtemp(prefix="changes_later-", dir=os.environ.get("BLUEFOLD_CHECKS"))
    print("Project:", WORK, "engine", api.version(), "from", Path(api.__file__).parent)
    for name in a.names or ("later", "limit", "seeds"):
        began = time.monotonic()
        said = globals()[name]()
        print(f"{name}: ok, {time.monotonic() - began:.0f} s. {said}", flush=True)
