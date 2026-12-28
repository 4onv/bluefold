"""Guardrails for cross-load decisions, price evidence and offline re-ranking."""

import math

import pytest

from bluefold import api, benchmarks, platforms
from bluefold.benchmark_metrics import summarize
from bluefold.benchmark_optimization import assess, settings
from bluefold.engine import Problem


def config(**options):
    side = dict(target={"server": "x"}, hourlyPrice=1)
    return dict(before=side, after=side, optimization=dict(levels=[1, 2], **options))


def test_default_profile_and_validation():
    plan = benchmarks._settings(config())["optimization"]
    assert plan["minPassRate"] == 90 and plan["goal"] == "throughput"
    assert not plan["gpu"] and not plan["stream"]
    for changes in (dict(optimization=None), dict(concurrency=2), dict(before=None),
                    dict(before=dict(inputPrice=1, outputPrice=2, hourlyPrice=1)),
                    dict(before=dict(hourlyPrice=-1)), dict(before=dict(hourlyPrice=True)),
                    dict(before=dict(quantization="A"*49)), dict(before=dict(hourlyPrice=math.inf))):
        with pytest.raises(Problem):
            benchmarks._settings(dict(config(), **changes))
    for levels in ([1], [0, 2], [1, 1], [2, 1], [1, 9], [True, 3], [1, "2"], None):
        with pytest.raises(Problem):
            benchmarks._settings(dict(config(), optimization=dict(levels=levels)))
    with pytest.raises(Problem, match="prices"):
        benchmarks._settings(dict(config(goal="cost"), after=dict(target={})))
    for opts in (dict(gpu=1), dict(stream="yes"), dict(minPassRate=False), dict(minPassRate=101),
                 dict(maxP95Ms=math.nan), dict(maxTtftMs=8), dict(minRequestsPerSecond=0),
                 dict(goal="unknown"), dict(goal=[]), dict(command="bad")):
        with pytest.raises(Problem):
            benchmarks._settings(config(**opts))


@pytest.mark.skipif(platforms.WINDOWS, reason="Windows can view saved optimizations only")
def test_preview_limits_and_no_implicit_remote_monitor(place):
    key = api.add_model_server("Test", "https://model.example.invalid/v1", "model")["id"]
    side = dict(target=dict(server=key))
    cfg = dict(config(), before=side, after=side, repeats=5, warmup=3)
    preview = api.benchmark_preview(place, cfg)
    assert preview["requests"] == 172 and preview["maxOutputTokens"] == 172 * 128
    assert preview["optimization"]["levels"] == [1, 2]
    with pytest.raises(Problem, match="GPU sampling"):
        api.benchmark_preview(place, dict(cfg, optimization=dict(levels=[1, 2], gpu=True)))
    with pytest.raises(Problem, match="500"):
        api.benchmark_preview(place, dict(cfg, optimization=dict(levels=[1, 2, 3, 4, 5, 6])))
    api.import_agent_run(place, "one", [dict(id="case", prompt="p", expected="y", response="n")])
    with pytest.raises(Problem, match="concurrency level"):
        api.benchmark_preview(place, dict(cfg, version="one"))


def level(n, before="pp", after="pp", *, first=10, with_cost=True, seconds=1):
    names = {"p": "passed", "f": "failed", "c": "capped", "e": "error"}
    rows, passes, failures = [], {}, {}
    for side, grades in (("before", before), ("after", after)):
        passes[side] = {(i, 0) for i, grade in enumerate(grades) if grade == "p"}
        failures[side] = {(i, 0) for i, grade in enumerate(grades) if grade == "f"}
        for i, grade in enumerate(grades):
            rows.append(dict(side=side, case=i, attempt=0, status=names[grade], elapsedMs=100 / n, ttftMs=first,
                             costUsd=(1 if side == "before" else .1) if with_cost else None))
    return dict(level=n, passes=passes, failures=failures, summary=summarize(rows, 2, 1, seconds, seconds / 2))


def decide(*rows, complete=True, **changes):
    opts = dict(levels=[1, 2], minPassRate=50, goal="cost", stream=True)
    return assess(settings({**opts, **changes}, benchmarks._settings(config())), rows, complete)


def test_a_fast_cheap_candidate_must_retain_each_pass():
    result = decide(level(1, "pf", "fp"), level(2, "fp", "fp", seconds=.01))
    assert result["recommendation"] == dict(level=1, side="before")
    row = result["levels"][1]["summary"]
    assert row["regressed"] == 0  # A same-load comparison alone would miss both losses.
    assert row["before"]["lost"] == row["after"]["lost"] == [dict(case=0, attempt=0)]
    assert row["after"]["reasons"] == ["Lost baseline passes"]
    assert decide(level(1), level(2), goal="latency")["recommendation"] == dict(level=2, side="before")
    assert decide(level(1), level(2, seconds=.5), goal="throughput")["recommendation"] == dict(level=2, side="after")


def test_incomplete_or_unpriced_sweeps_cannot_win():
    for reason in (decide(level(1), level(2), complete=False), decide(level(1)),
                   decide(level(1, "pc"), level(2)), decide(level(1), level(2, with_cost=False)),
                   decide(level(1, "ff", "ff"), level(2, "ff", "ff"), minPassRate=0),
                   decide(level(1), level(2), maxP95Ms=49), decide(level(1), level(2), minRequestsPerSecond=5),
                   decide(level(1), level(2, first=None), maxTtftMs=9)):
        assert reason["recommendation"] is None and reason["reason"]
    result = decide(level(1, after="pe"), level(2, after="pc"), maxP95Ms=50, maxTtftMs=10)
    assert result["recommendation"] == dict(level=2, side="before")
    assert "Incomplete grades" in result["levels"][1]["summary"]["after"]["reasons"]


def test_first_token_evidence_and_hourly_cost():
    rows = [dict(side="before", case=i, attempt=0, status="passed", elapsedMs=50, ttftMs=t)
            for i, t in enumerate([1, 10, 30, 40])]
    stats = summarize(rows, 4, 1, .25, 0, before_hourly=36)["before"]
    assert stats["p50TtftMs"] == 10 and stats["p95TtftMs"] == 40
    assert stats["totalCostUsd"] == pytest.approx(.0025) and stats["totalTokens"] is None
    rows[1]["ttftMs"] = None
    stats = summarize(rows, 4, 1, .25, 0)["before"]
    assert stats["ttftCount"] == 3 and stats["p95TtftMs"] is None
    for invalid in (51, -1, True, math.inf):
        rows[1]["ttftMs"] = invalid
        with pytest.raises(Problem, match="First-token"):
            summarize(rows, 4, 1, .25, 0)
