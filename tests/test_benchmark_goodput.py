"""Useful throughput requires actual, matched request timings and complete grades."""

import json
from copy import deepcopy

import pytest

from bluefold import api, benchmark_verification, benchmarks, platforms, traces
from bluefold.benchmark_metrics import goodput, summarize
from bluefold.benchmark_optimization import assess
from bluefold.benchmark_runner import _outcomes
from bluefold.engine import Problem

from .test_benchmarks import config, finished, relabel, server, start, suite  # noqa: F401 - loopback fixtures


def timed(elapsed=100, first=25, status="passed", **extra):
    return dict(status=status, elapsedMs=elapsed, ttftMs=first, **extra)


def test_goodput_counts_each_pass_once_and_excludes_wrong_answers():
    rows = [timed(), timed(101), timed(first=26), timed(101, 26), timed(120, 40, "failed")]
    result = goodput(rows, dict(maxP95Ms=100, maxTtftMs=25), 5, .5)
    assert result == dict(goodputPerSecond=2, inBudgetPasses=1, latePasses=3, missedLatency=2, missedTtft=2)
    assert goodput(rows, {}, 5, .5)["goodputPerSecond"] == 8
    assert goodput([timed(first=None)], dict(maxP95Ms=100), 1, 1)["inBudgetPasses"] == 1
    assert goodput([timed(status="failed")], {}, 1, 1)["goodputPerSecond"] == 0


@pytest.mark.parametrize("row", [
    None, {}, timed(None), timed(0), timed(10**400), timed(False), timed(float("nan")), timed(float("inf")), timed(-1),
    timed(first=None), timed(first=101), timed(first=True), timed(first=-1), timed(status="capped"),
    timed(status="error"), timed(status="ungraded"), timed(status="failed", first=None),
])
def test_goodput_requires_complete_graded_timing_data(row):
    assert all(v is None for v in goodput([row], dict(maxTtftMs=25), 1, 1).values())
    assert goodput([timed()], {}, 2, 1)["goodputPerSecond"] is None
    assert goodput([timed()], {}, 1, 0)["goodputPerSecond"] is None
    assert goodput([timed()], {}, 1, .01)["goodputPerSecond"] is None


def test_visible_text_gap_needs_multiple_chunks_and_full_coverage():
    values = [timed(textChunks=3, lastTextMs=95, maxTextGapMs=45),
              timed(textChunks=2, lastTextMs=70, maxTextGapMs=45)]
    rows = [dict(value, case=i, side="before", attempt=0) for i, value in enumerate(values)]
    result = summarize(rows, 2, 1, 1, 1)["before"]
    assert result["gapCount"] == 2 and result["p95MaxTextGapMs"] == 45
    for change in (dict(textChunks=1), dict(lastTextMs=101), dict(maxTextGapMs=71), dict(maxTextGapMs=None)):
        partial = summarize([rows[0], rows[1] | change], 2, 1, 1, 1)["before"]
        assert partial["gapCount"] == 1 and partial["p95MaxTextGapMs"] is None


def test_rank_by_individual_tails_while_enforcing_percentiles_and_lost_passes():
    plan = dict(levels=[1, 2], goal="goodput", stream=True, maxP95Ms=100, maxTtftMs=25)
    options = benchmarks._settings(dict(before={}, after={}, optimization=plan))["optimization"]

    def load(n):
        # The candidate misses latency on request 0 and first token on request 1.
        # Both P95s still pass. The overlap cannot be inferred from a percentile.
        rows = []
        for i in range(20):
            before = timed()
            after = timed(101 if i == 0 or n == 2 and i == 2 else 100, 26 if i == 1 else 25)
            rows.extend([dict(before, case=i, attempt=0, side="before"),
                         dict(after, case=i, attempt=0, side="after")])
        summary = summarize(rows, 20, 1, 1.05 if n == 1 else 2, 1 if n == 1 else .5, options=options)
        return dict(level=n, summary=summary, passes=_outcomes(rows, "passed"), failures=_outcomes(rows, "failed"))

    report = assess(options, [load(1), load(2)], True)
    a = report["levels"][0]["summary"]["after"]
    assert a["p95Ms"] == 100 and a["p95TtftMs"] == 25
    assert a["requestsPerSecond"] == 20 and a["goodputPerSecond"] == 18
    assert report["recommendation"] == dict(side="before", level=1)
    assert "P95 latency above limit" in report["levels"][1]["summary"]["after"]["reasons"]
    assert assess(dict(options, goal="throughput"), [load(1), load(2)], True)["recommendation"] == dict(side="after", level=1)
    assert not assess(options, [load(1), load(2)], False)["recommendation"]


@pytest.fixture
def measured(place, config):  # noqa: F811
    suite(place)
    config.update(version="suite", repeats=2, optimization=dict(levels=[1, 2], minPassRate=50, goal="goodput"))
    key = start(place, config)
    first = finished(place, key, "done")
    assert first["optimization"]["recommendation"]["side"] == "before"
    for level in first["optimization"]["levels"]:
        for side in ("before", "after"):
            point = level["summary"][side]
            assert point["goodputPerSecond"] == point["passed"] / point["activeSeconds"]
        assert "Lost baseline passes" in level["summary"]["after"]["reasons"]
    return first


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_legacy_review_and_verification_use_saved_attempts_without_mutating_the_run(place, measured, server):  # noqa: F811
    key = measured["id"]
    with traces.store(place, writing=True) as db:
        original = benchmarks.get(db, key)
        report = original["optimization"]
        report["settings"]["goal"] = original["config"]["optimization"]["goal"] = "throughput"
        for level in report["levels"]:
            for side in ("before", "after"):
                point = level["summary"][side]
                for name in goodput([], {}, 0, 0):
                    del point[name]
                point["activeSeconds"] = 2 / level["level"]
                point["requestsPerSecond"] = 8 / point["activeSeconds"]
                point["p95Ms"] = 100 * level["level"]
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer,'$.elapsedMs',
                      CASE WHEN attempt < 2 THEN 100 ELSE 200 END) WHERE benchmark=?""", (key,))
        benchmarks.update(db, original)
    strict = api.review_optimization(place, key, dict(goal="goodput", maxP95Ms=100))
    assert strict["recommendation"] == dict(side="before", level=1)
    assert strict["levels"][1]["summary"]["before"]["latePasses"] == 4
    relaxed = api.review_optimization(place, key, dict(goal="goodput", maxP95Ms=200))
    assert relaxed["recommendation"] == dict(side="before", level=2)
    assert relaxed["levels"][1]["summary"]["before"]["goodputPerSecond"] == 4
    proposed = dict(original["config"], confirmOf=key, optimization=strict["settings"])
    preview = api.benchmark_preview(place, proposed)
    assert preview["verification"]["choice"] == strict["recommendation"]
    assert len(server.calls) == 32
    with traces.store(place) as db:
        saved = benchmarks.get(db, key)
        snapshot = deepcopy(saved)
        benchmark_verification.source(db, saved, proposed, preview, saved["source"])
        assert saved == snapshot == original
    result = finished(place, api.run_benchmark(place, proposed, preview["stamp"], approved=True)["id"], "done")
    check = result["verification"]
    assert check["goal"] == "goodput" and check["original"]["selected"] == 2
    assert "PRIVATE" not in json.dumps(check)


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_unusable_or_stale_measurements_do_not_fall_back_to_saved_goodput(place, measured):
    key = measured["id"]
    proposed = dict(measured["config"], confirmOf=key)
    for bad in ('{"status":"passed"}', '{', '{"status":"passed","elapsedMs":-1}'):
        with traces.store(place, writing=True) as db:
            db.execute("UPDATE benchmark_answers SET answer=? WHERE benchmark=? AND item=0 AND side='before' AND attempt=0",
                       (bad, key))
        for report in (api.review_optimization(place, key, {}), api.benchmark_result(place, key)["optimization"]):
            assert report["levels"][0]["summary"]["before"]["goodputPerSecond"] is None
            assert report["recommendation"] is None
        assert api.recent_benchmarks(place)[0]["detail"] == "Review goodput · 2 levels tested"
        with pytest.raises(Problem, match="recommendation|saved grades"):
            api.benchmark_preview(place, proposed)
    relabel(place)
    saved = api.benchmark_result(place, key)
    assert saved["stale"] and saved["optimization"]["recommendation"] is None
    assert saved["optimization"]["levels"][1]["summary"]["after"]["goodputPerSecond"] is None


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_verification_binds_individual_timings_even_if_percentiles_are_unchanged(place, measured, server):  # noqa: F811
    key = measured["id"]
    proposed = dict(measured["config"], confirmOf=key)
    preview = api.benchmark_preview(place, proposed)
    with traces.store(place, writing=True) as db:
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer,'$.elapsedMs', json_extract(answer,'$.elapsedMs') / 2.0)
                      WHERE benchmark=? AND item=0 AND side='after' AND attempt=0""", (key,))
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, proposed, preview["stamp"], approved=True)
    assert len(server.calls) == 32


def test_tpot_gate_uses_reported_tokens_and_never_counts_an_overlapping_miss_twice():
    rows = [timed(100, 25, outputTokens=4), timed(110, 30, outputTokens=4)]
    limits = dict(maxP95Ms=100, maxTtftMs=25, maxTpotMs=25)
    values = goodput(rows, limits, 2, .5)
    assert values["goodputPerSecond"] == 2 and values["latePasses"] == 1
    assert values["missedTpot"] == values["missedTtft"] == values["missedLatency"] == 1
    for invalid in (None, 0, 1, False, 2.5, "10", 10**400):
        assert goodput([timed(outputTokens=invalid)], limits, 1, 1)["goodputPerSecond"] is None


def test_tpot_requires_streaming_and_complete_usage():
    plan = dict(levels=[1, 2], goal="goodput", maxTpotMs=25)
    with pytest.raises(Problem, match="streaming"):
        benchmarks._settings(dict(before={}, after={}, optimization=plan))
    # The one-token demo cannot satisfy any TPOT limit.
    report = api.benchmark_example(dict(goal="goodput", maxTpotMs=5000))["optimization"]
    assert report["recommendation"] is None
    assert report["levels"][0]["summary"]["before"]["p95TpotMs"] is None


@pytest.mark.skipif(platforms.WINDOWS, reason="The worker requires local training support.")
def test_tpot_review_recomputes_times_and_binds_reported_token_counts(place, measured, server):  # noqa: F811
    key = measured["id"]
    with traces.store(place, writing=True) as db:
        original = benchmarks.get(db, key)
        original["config"]["optimization"]["stream"] = True
        report = original["optimization"]
        report["settings"]["stream"] = True
        for level in report["levels"]:
            for side in ("before", "after"):
                point = level["summary"][side]
                point["activeSeconds"] = 2 / level["level"]
                point["requestsPerSecond"] = 8 / point["activeSeconds"]
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer,'$.elapsedMs',100,'$.ttftMs',25,
                      '$.outputTokens', CASE WHEN attempt < 2 THEN 4 ELSE 3 END) WHERE benchmark=?""", (key,))
        benchmarks.update(db, original)
    strict = api.review_optimization(place, key, dict(goal="goodput", maxTpotMs=25))
    assert strict["levels"][0]["summary"]["before"]["p95TpotMs"] == 25
    assert strict["levels"][1]["summary"]["before"]["p95TpotMs"] == 37.5
    assert strict["recommendation"] == dict(side="before", level=1)
    assert api.review_optimization(place, key, dict(maxTpotMs=40))["recommendation"] == dict(side="before", level=2)
    proposed = dict(original["config"], confirmOf=key, optimization=strict["settings"])
    preview = api.benchmark_preview(place, proposed)
    with traces.store(place, writing=True) as db:
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer,'$.outputTokens',5)
                      WHERE benchmark=? AND item=0 AND side='after' AND attempt=0""", (key,))
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, proposed, preview["stamp"], approved=True)
    assert len(server.calls) == 32
