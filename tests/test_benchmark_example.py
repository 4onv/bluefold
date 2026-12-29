"""The example runs the same ranking and case checks without a saved destination."""

import socket

import pytest

from bluefold import benchmark_transport, benchmarks, traces
from bluefold.api import benchmark_example
from bluefold.engine import Problem, tasks


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("The example must stay offline and separate from project records")

    monkeypatch.setattr(traces, "store", refuse)
    monkeypatch.setattr(benchmarks, "_project", refuse)
    monkeypatch.setattr(benchmark_transport, "describe", refuse)
    monkeypatch.setattr(benchmark_transport, "open_target", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(tasks, "begin", refuse)


def test_example_measures_every_reply_and_suggests_a_smaller_gap():
    result = benchmark_example()
    report = result["optimization"]
    assert result["repeats"] == 1 and result["names"] == [f"RF-{i:03}" for i in range(1, 9)]
    assert report["complete"] and report["settings"]["levels"] == [1, 2, 4]
    assert report["settings"]["goal"] == "throughput" and report["settings"]["maxP95Ms"] == 250
    assert report["recommendation"] == dict(side="before", level=2)
    assert report["refinement"] == dict(side="before", level=3, lower=2, upper=4)
    first, second, last = (item["summary"]["before"] for item in report["levels"])
    assert first["requestsPerSecond"] == 8
    assert second["p95Ms"] == 165 and second["goodputPerSecond"] == 12.5
    assert second["activeSeconds"] == .64 and second["inBudgetPasses"] == second["passed"] == 8
    assert second["costPerPass"] == pytest.approx(.64 * 2.4 / 3600 / 8)
    assert last["p95Ms"] == 255 and last["reasons"] == ["P95 latency above limit"]
    assert last["missedLatency"] == last["latePasses"] == 2 and last["inBudgetPasses"] == 6
    assert last["requestsPerSecond"] > second["requestsPerSecond"] and last["goodputPerSecond"] < second["goodputPerSecond"]
    for row in report["levels"]:
        summary = row["summary"]
        assert summary["regressed"] == 1 and summary["paired"] == 8
        assert summary["after"]["lost"] == [dict(case=0, attempt=0)]
        assert summary["after"]["reasons"] == ["Lost baseline passes"]
        assert summary["after"]["requestsPerSecond"] > summary["before"]["requestsPerSecond"]
        assert summary["after"]["costPerPass"] < summary["before"]["costPerPass"]
        for side in ("before", "after"):
            assert summary[side]["ttftCount"] == 8 and summary[side]["gapCount"] == 0
            assert summary[side]["p95MaxTextGapMs"] is None


def test_inspect_simulated_regression_and_single_token_fields():
    example = benchmark_example(case=0, level=2)
    assert example["name"] == "RF-001" and "refund cleared" in example["prompt"]
    assert example["before"]["response"] == example["expected"] == "settled"
    assert example["before"]["status"] == "passed"
    assert example["after"]["response"] == "pending" and example["after"]["status"] == "failed"
    for side in ("before", "after"):
        answer = example[side]
        assert answer["outputTokens"] == answer["textChunks"] == 1 and answer["maxTextGapMs"] is None
        assert 0 < answer["ttftMs"] == answer["lastTextMs"] < answer["elapsedMs"]
        assert answer["costUsd"] is None and not answer["capped"] and not answer["error"]
    assert benchmark_example(refine=True, case=7, level=3)["after"]["status"] == "passed"


def test_refinement_and_review_recalculate_the_actual_measurements():
    initial = benchmark_example()
    assert benchmark_example(dict(goal="goodput"))["optimization"]["refinement"]["level"] == 3
    refined = benchmark_example(refine=True)["optimization"]
    assert refined["recommendation"] == dict(side="before", level=3) and "refinement" not in refined
    assert refined["settings"]["levels"] == [1, 2, 3, 4]
    best = refined["levels"][2]["summary"]["before"]
    assert best["p95Ms"] == 189 and best["goodputPerSecond"] == pytest.approx(8 / .56)
    assert benchmark_example(dict(goal="latency"))["optimization"]["recommendation"] == dict(side="before", level=1)
    assert benchmark_example(dict(goal="cost"))["optimization"]["recommendation"] == dict(side="before", level=2)
    assert benchmark_example(dict(maxP95Ms=100))["optimization"]["recommendation"] is None
    assert benchmark_example(dict(maxTtftMs=140), refine=True)["optimization"]["recommendation"] == dict(side="before", level=1)
    relaxed = benchmark_example(dict(maxP95Ms=None, goal="goodput"))["optimization"]
    assert relaxed["recommendation"] == dict(side="before", level=4)
    highest = relaxed["levels"][-1]["summary"]["before"]
    assert highest["latePasses"] == 0 and highest["goodputPerSecond"] == highest["requestsPerSecond"]
    assert benchmark_example() == initial


@pytest.mark.parametrize("params", [
    dict(limits=[]), dict(limits={"levels": [1, 3]}), dict(limits={"stream": False}),
    dict(limits={"goal": "unknown"}), dict(limits={"maxTtftMs": -1}), dict(limits={"minPassRate": True}),
    dict(refine=1), dict(attempt=1), dict(attempt=False), dict(case=1), dict(level=1),
    dict(case=True, level=1), dict(case=8, level=1), dict(case=0, level=True), dict(case=-1, level=2),
    dict(case=0, level=3), dict(case=0, level=5, refine=True),
])
def test_example_rejects_unavailable_inputs(params):
    with pytest.raises(Problem):
        benchmark_example(**params)
