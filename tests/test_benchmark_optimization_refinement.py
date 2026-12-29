"""Bound adaptive throughput experiments to a measured pass-preserving interval."""

import pytest

from bluefold import api, benchmarks, platforms, traces
from bluefold.benchmark_metrics import summarize
from bluefold.benchmark_optimization import assess, rank
from bluefold.engine import Problem

from .test_benchmarks import config, finished, relabel, server, start, suite  # noqa: F401 - loopback fixtures


def load(n, *, before="pppppp", after="pppppp", p95=80, first=10, seconds=(2, 1)):
    rows, passes, failures = [], {}, {}
    for side, grades in (("before", before), ("after", after)):
        passes[side] = {(i, 0) for i, grade in enumerate(grades) if grade == "p"}
        failures[side] = {(i, 0) for i, grade in enumerate(grades) if grade == "f"}
        for i, grade in enumerate(grades):
            rows.append(dict(side=side, case=i, attempt=0, status={"p": "passed", "f": "failed", "c": "capped"}[grade],
                             elapsedMs=p95, ttftMs=first, costUsd=.001))
    return dict(level=n, summary=summarize(rows, 6, 1, *seconds), passes=passes, failures=failures)


def sweep(*loads, complete=True, **changes):
    side = dict(inputPrice=1, outputPrice=1)
    plan = dict(goal="throughput", levels=[row["level"] for row in loads], maxP95Ms=100, stream=True, minPassRate=50)
    options = benchmarks._settings(dict(before=side, after=side, optimization=plan | changes))["optimization"]
    return assess(options, loads, complete)


def test_probe_the_gap_above_the_winning_endpoint_under_reviewed_limits():
    result = sweep(load(1), load(2, p95=100, seconds=(1, .5)), load(5, p95=101, seconds=(.5, .4)))
    assert result["recommendation"] == dict(side="after", level=2)
    assert result["refinement"] == dict(side="after", level=3, lower=2, upper=5)
    reviewed = rank(dict(result["settings"], maxP95Ms=101), result["levels"], True)
    assert reviewed["recommendation"] == dict(side="after", level=5)
    assert "refinement" not in reviewed
    assert rank(result["settings"], result["levels"], True)["refinement"] == result["refinement"]

    for p95 in (None, 100):
        result = sweep(load(1, seconds=(.4, 1)), load(5, p95=120, first=30), maxTtftMs=20, maxP95Ms=p95)
        assert result["refinement"] == dict(side="before", level=3, lower=1, upper=5)


def test_probe_requires_complete_graded_sweep_and_only_a_timing_violation():
    for report in (
        sweep(load(1), load(4, p95=150), complete=False),
        sweep(load(1), load(4, p95=150), goal="cost"),
        sweep(load(1), load(4, p95=150), goal="latency"),
        sweep(load(1), load(4, p95=150), maxP95Ms=None),
        sweep(load(1), load(2, p95=150), load(5, p95=200)),
        sweep(load(1), load(4), load(6, p95=150)),
        sweep(load(1), load(4, p95=150, seconds=(2, 3)), minRequestsPerSecond=5),
        sweep(load(1), load(4, p95=150, first=None), maxTtftMs=20),
        sweep(load(1), load(4, p95=150), load(6, p95=200, before="cppppp")),
        sweep(load(1), load(4, p95=150, after="fppppp")),
    ):
        assert "refinement" not in report


def test_upper_load_must_preserve_fixes_even_at_the_same_pass_rate():
    def point(n, after):
        return load(n, before="pppfff", after=after, p95=80 if n == 1 else 150)

    same = sweep(point(1, "ppppff"), point(5, "ppppff"))
    assert same["refinement"]["side"] == "after"
    swapped = sweep(point(1, "ppppff"), point(5, "pppfpf"))
    assert swapped["recommendation"] == same["recommendation"]
    assert "refinement" not in swapped


@pytest.fixture
def measured(place, config):  # noqa: F811
    suite(place)
    config.update(version="suite", optimization=dict(levels=[1, 4], goal="throughput", maxP95Ms=100, minPassRate=50))
    saved = finished(place, start(place, config), "done")
    key = saved["id"]
    # Keep the real grades and overwrite only loopback timings for a deterministic boundary.
    with traces.store(place, writing=True) as db:
        record = benchmarks.get(db, key)
        report = record["optimization"]
        for row in report["levels"]:
            for side in ("before", "after"):
                row["summary"][side]["p95Ms"] = 80 if row["level"] == 1 else 120
        record["optimization"] = rank(report["settings"], report["levels"], True)
        benchmarks.update(db, record)
    return key, dict(record["config"], refineOf=key, optimization=dict(report["settings"], levels=[1, 2, 4]))


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_open_and_recalculate_withhold_probes_for_stale_or_incomplete_evidence(place, measured, server):  # noqa: F811
    key, proposal = measured
    preview = api.benchmark_preview(place, proposal)
    assert api.benchmark_result(place, key)["optimization"]["refinement"]["level"] == 2
    assert api.review_optimization(place, key, {})["refinement"]["level"] == 2
    with traces.store(place, writing=True) as db:
        db.execute("DELETE FROM benchmark_answers WHERE benchmark=? AND item=0 AND side='after'", (key,))
    assert "refinement" not in api.benchmark_result(place, key)["optimization"]
    assert "refinement" not in api.review_optimization(place, key, {})
    with pytest.raises(Problem, match="no longer supports"):
        api.run_benchmark(place, proposal, preview["stamp"], approved=True)
    relabel(place)
    with pytest.raises(Problem, match="workload"):
        api.benchmark_preview(place, proposal)
    assert "refinement" not in api.benchmark_result(place, key)["optimization"]
    with pytest.raises(Problem, match="unchanged cases"):
        api.review_optimization(place, key, {})
    assert len(server.calls) == 16


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_probe_rechecks_limits_loads_and_approval_against_the_original_sweep(place, measured, server):  # noqa: F811
    key, proposal = measured
    plan = proposal["optimization"]
    # Locally reviewed limits may differ, provided they still identify this exact gap.
    proposal["optimization"] = dict(plan, maxP95Ms=110)
    preview = api.benchmark_preview(place, proposal)
    assert preview["refinement"] == dict(level=2, lower=1, upper=4, side="before")
    assert preview["requests"] == 24 and "verification" not in preview
    with pytest.raises(Problem, match="approve"):
        api.run_benchmark(place, proposal, preview["stamp"])
    for patch in (dict(confirmOf=key), dict(refineOf=None), dict(timeout=45), dict(warmup=1),
                  dict(after=dict(proposal["after"], outputPrice=7)), dict(before=proposal["after"]),
                  dict(optimization=dict(plan, levels=[1, 3, 4])), dict(optimization=dict(plan, levels=[1, 2])),
                  dict(optimization=dict(plan, stream=True)), dict(optimization=dict(plan, goal="cost")),
                  dict(optimization=dict(plan, maxP95Ms=120))):
        with pytest.raises(Problem):
            api.benchmark_preview(place, dict(proposal, **patch))
    assert len(server.calls) == 16
    repeat = api.run_benchmark(place, proposal, preview["stamp"], approved=True)["id"]
    result = finished(place, repeat, "done")
    assert result["config"] == proposal and "verification" not in result
    assert len(server.calls) == 40
    # A still-eligible boundary with changed timings needs a fresh approval.
    with traces.store(place, writing=True) as db:
        record = benchmarks.get(db, key)
        record["optimization"]["levels"][1]["summary"]["before"]["p95Ms"] = 130
        benchmarks.update(db, record)
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, proposal, preview["stamp"], approved=True)
    assert len(server.calls) == 40


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_goodput_probe_uses_request_times_and_binds_them_to_approval(place, measured, server):  # noqa: F811
    key, proposal = measured
    proposal["optimization"]["goal"] = "goodput"
    with traces.store(place, writing=True) as db:
        record = benchmarks.get(db, key)
        for row in record["optimization"]["levels"]:
            for side in ("before", "after"):
                row["summary"][side].update(activeSeconds=1, requestsPerSecond=4)
        benchmarks.update(db, record)
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer, '$.elapsedMs',
                      CASE WHEN attempt=0 THEN 80 ELSE 120 END) WHERE benchmark=?""", (key,))
    preview = api.benchmark_preview(place, proposal)
    assert preview["refinement"] == dict(level=2, lower=1, upper=4, side="before")
    with traces.store(place, writing=True) as db:
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer, '$.elapsedMs', 70)
                      WHERE benchmark=? AND attempt=0 AND item=0""", (key,))
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, proposal, preview["stamp"], approved=True)
    with traces.store(place, writing=True) as db:
        record = benchmarks.get(db, key)
        record["optimization"]["levels"][0]["summary"]["before"]["activeSeconds"] = 0.9
        benchmarks.update(db, record)
    assert api.review_optimization(place, key, dict(goal="goodput"))["recommendation"] is None
    assert len(server.calls) == 16
