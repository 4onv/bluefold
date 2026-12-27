"""Use a temporary project, the TRL stand-in and its uppercase echo model."""

import os

import pytest

from bluefold import api

from .engine.test_tools_and_models import base  # noqa: F401 - local model server fixture
from .test_traces import STREAM, label, ref


@pytest.mark.skipif(os.name == "nt", reason="The training stand-in needs a POSIX host")
def test_train_from_eval_and_score_the_same_cases_before_and_after(place, base, ft):  # noqa: F811
    example = label(place, api.import_trace(place, STREAM, "train", "v1"), prompt="sample", expected="SAMPLE", actual="wrong", use="train")
    for name, prompt, expected in [("case-B", "hello", "HELLO"), ("case-A", "world", "BASE WORLD")]:
        label(place, api.import_trace(place, STREAM, name, "v1"), prompt=prompt, expected=expected, actual="")

    suite = api.regression_suite(place, "v1")
    assert suite["inputs"] == [{"id": "case-B", "prompt": "hello"}, {"id": "case-A", "prompt": "world"}]
    export = api.trace_training_data(place, "sft", [ref(example)])
    made = api.create_run(place, export["path"], place / "practice.jsonl", **base, device="cpu", settings={"maxSteps": 2, "batch": 1})
    assert made["rows"]["train"] == 1
    run = made["run"]
    ft("run", run)
    assert api.run(place, run)["state"] == "finished"

    for version, original in (("original", True), ("trained", False)):
        task = api.ask(questions=suite["inputs"], project=place, run=run, base=original)
        result = api.task(task["id"], wait=20)
        assert result["state"] == "done", result
        answers = [dict(id=a["id"], response=a["response"], capped=a["capped"], inputTokens=a["inputTokens"],
                        outputTokens=a["tokens"], generationMs=a["ms"]) for a in result["result"]["answers"]]
        scored = api.score_traces(place, "v1", version, suite["stamp"], answers)
        assert scored == {"version": version, "scored": 2, "missing": 0}
        assert api.regression_suite(place, version)["inputs"] == suite["inputs"]

    assert api.regression_suite(place, "v1") == suite
    pairs = api.compare_traces(place, "original", "trained")
    assert {p["name"]: p["change"] for p in pairs} == {"case-B": "fixed", "case-A": "regressed"}
    assert all(p["after"]["toolCalls"] == 0 and p["after"]["status"] == "unknown" for p in pairs)
    for pair in pairs:
        for side in ("before", "after"):
            trace = pair[side]
            assert trace["capped"] is False and (trace["inputTokens"], trace["outputTokens"]) == (2, 1)
            assert trace["generationMs"] == 10 and trace["durationMs"] is None
