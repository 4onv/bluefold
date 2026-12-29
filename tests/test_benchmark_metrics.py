"""Pair numeric benchmark measurements without retaining task text."""

import json

import pytest

from bluefold.benchmark_metrics import summarize
from bluefold.engine import Problem


def request(side, case=0, attempt=0, status="passed", **values):
    return dict(dict(case=case, attempt=attempt, side=side, status=status, elapsedMs=100,
                     inputTokens=3, outputTokens=7, costUsd=0.01), **values)


def test_latency_nearest_rank_and_wall_throughput_not_sum_of_durations():
    rows = [request(side, i, elapsedMs=(i + 1) * 10) for side in ("before", "after") for i in range(20)]
    result = summarize(rows, 20, 1, 1.0, 0.5)
    a, b = result["before"], result["after"]
    assert a["p50Ms"] == 100 and a["p95Ms"] == 190
    assert a["requestsPerSecond"] == 20 and b["requestsPerSecond"] == 40
    assert a["outputTokensPerSecond"] == 140 and b["outputTokensPerSecond"] == 280
    assert result["paired"] == result["expected"] == 20
    assert result["status"] == "review"
    assert any("Fewer than" in text for text in result["notes"])
    assert any("repeated attempts" in text for text in result["notes"])


def test_net_gain_keeps_regression_visible_and_failures_in_the_bill():
    rows = [request(side, i, status="passed" if i in wins else "failed", prompt="PRIVATE", response="SECRET")
            for side, wins in (("before", {0}), ("after", {1, 2})) for i in range(4)]
    result = summarize(rows, 4, 1, 1, 0.1)
    assert result["status"] == "attention"
    assert result["fixed"] == 2 and result["regressed"] == 1 and result["paired"] == 4
    assert result["cases"][0] == dict(case=0, before=1, after=0, paired=1, fixed=0, regressed=1,
                                       unstable=False, firstRegression=0)
    assert result["before"]["tokensPerPass"] == 40
    assert result["after"]["tokensPerPass"] == 20
    assert result["after"]["costPerPass"] == 0.02
    assert result["before"]["totalCostUsd"] == result["after"]["totalCostUsd"] == 0.04
    assert "PRIVATE" not in json.dumps(result) and "SECRET" not in json.dumps(result)


def test_pairs_use_case_and_attempt_even_if_network_completes_out_of_order():
    rows = [request("before", 1, 1), request("after", 0, 0), request("after", 1, 1, "failed"),
            request("before", 0, 0), request("before", 1, 0, "failed"), request("before", 0, 1),
            request("after", 1, 0), request("after", 0, 1)]
    result = summarize(rows, 2, 2, 2, 2)
    assert result == summarize(rows[::-1], 2, 2, 2, 2)
    assert result["regressed"] == result["fixed"] == result["unstable"] == 1
    assert result["cases"][0]["firstRegression"] is None
    assert result["cases"][1] == dict(case=1, before=1, after=1, paired=2, fixed=1, regressed=1,
                                       unstable=True, firstRegression=1)
    assert result["status"] == "attention"


def test_repeats_do_not_hide_instability_or_create_independent_cases():
    rows = [request(side, 0, i, "passed" if side == "after" and i else "failed")
            for i in range(30) for side in ("before", "after")]
    result = summarize(rows, 1, 30, 2, 2)
    assert result["unstable"] == 1 and result["regressed"] == 0 and result["fixed"] == 29
    assert result["status"] == "attention"
    assert any("Fewer than" in text for text in result["notes"])


def test_missing_partner_and_error_do_not_create_false_regressions_or_short_latencies():
    rows = [request("before"), request("after", attempt=1, status="failed"),
            request("after", status="error", elapsedMs=1), request("before", attempt=2),
            request("after", attempt=2, elapsedMs=500)]
    report = summarize(rows, 1, 3, 1, 2)
    b = report["after"]
    assert report["status"] == "incomplete" and report["paired"] == 1
    assert report["regressed"] == report["fixed"] == 0
    assert report["cases"][0]["before"] == report["cases"][0]["after"] == 1
    assert report["unstable"] == 1
    assert b["count"] == 3 and b["error"] == 1 and b["passed"] == b["failed"] == 1
    assert b["p50Ms"] == 100 and b["p95Ms"] == 500
    assert b["requestsPerSecond"] == 1 and b["outputTokensPerSecond"] is None
    assert b["tokensPerPass"] is b["costPerPass"] is None
    assert report["before"]["totalTokens"] is report["before"]["totalCostUsd"] is None
    assert any("Request errors" in text for text in report["notes"])


def test_partial_run_with_a_regression_needs_attention_even_when_a_side_is_missing_rows():
    result = summarize([request("before"), request("after", status="failed")], 2, 1, 1, 2)
    assert result["regressed"] == 1 and result["status"] == "attention"
    assert result["paired"] == 1 and result["cases"][1]["paired"] == 0
    assert any("missing" in text for text in result["notes"])


@pytest.mark.parametrize("gap", ["ungraded", "capped"])
def test_ungraded_responses_count_toward_load_only(gap):
    rows = [request("before"), request("after", status=gap), request("before", 1), request("after", 1)]
    result = summarize(rows, 2, 1, 2, 2)
    side = result["after"]
    assert result["paired"] == 1 and result["regressed"] == 0 and result["status"] == "incomplete"
    assert side[gap] == 1 and side["requestsPerSecond"] == 1 and side["outputTokensPerSecond"] == 7
    assert side["totalTokens"] == 20 and side["totalCostUsd"] == 0.02
    assert side["costPerPass"] is side["tokensPerPass"] is None


def test_partial_token_and_price_coverage_is_not_free_and_output_usage_is_distinct():
    rows = [request("before"), request("after"), request("before", 1, outputTokens=None),
            request("after", 1, inputTokens=None, costUsd=None)]
    result = summarize(rows, 2, 1, 1, 1)
    a, b = result["before"], result["after"]
    assert a["tokenCount"] == b["tokenCount"] == b["costCount"] == 1
    assert a["outputTokensPerSecond"] is None and b["outputTokensPerSecond"] == 14
    assert a["costPerPass"] == 0.01 and a["costCount"] == 2
    assert a["totalTokens"] is b["totalTokens"] is b["tokensPerPass"] is None
    assert b["totalCostUsd"] is b["costPerPass"] is None
    assert any("token" in text for text in result["notes"])
    assert any("Cost" in text for text in result["notes"])


def test_valid_zero_is_distinct_from_missing_usage_and_absent_passes():
    rows = [request("before", status="failed"), request("after", costUsd=0, elapsedMs=0, inputTokens=0, outputTokens=0)]
    result = summarize(rows, 1, 1, 1, 0)
    a, b = result["before"], result["after"]
    assert a["tokensPerPass"] is a["costPerPass"] is None
    assert b["costPerPass"] == b["tokensPerPass"] == b["p95Ms"] == 0
    assert b["requestsPerSecond"] is b["outputTokensPerSecond"] is None
    all_failed = summarize([request(side, status="failed") for side in ("before", "after")], 1, 1, 1, 1)
    assert all_failed["status"] == "attention"


@pytest.mark.parametrize("rows", [[], [request("before")], [request("after", status="error")]])
def test_empty_or_cancelled_batch_can_be_saved_as_incomplete(rows):
    result = summarize(rows, 2, 2, 0, 0)
    assert result["expected"] == 4 and result["paired"] == 0
    assert result["status"] == "incomplete" and result["after"]["p95Ms"] is None
    assert result["after"]["requestsPerSecond"] is None
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("rows", [
    [request("after"), request("after")], [request("before", -1)], [request("before", 1)],
    [request("candidate")], [request("before", attempt=True)], [request("after", attempt=1)],
    [request("after", status="ok")], [request("after", elapsedMs=float("nan"))],
    [request("before", costUsd=float("inf"))], [request("after", outputTokens=-1)], [request("after", inputTokens=False)],
])
def test_bad_identity_or_measurement_is_rejected(rows):
    with pytest.raises(Problem):
        summarize(rows, 1, 1, 1, 1)


@pytest.mark.parametrize("args", [(True, 1, 1, 1), (1, 0, 1, 1), (1, 1, 0, -1), (1, 1, float("nan"), 0)])
def test_invalid_plan_and_wall_times(args):
    with pytest.raises(Problem):
        summarize([], *args)


def test_latency_tradeoffs_are_for_review_only_on_stable_complete_measurements():
    rows = [request("before"), request("after", elapsedMs=50, costUsd=0.02)]
    result = summarize(rows, 1, 1, 0.1, 0.05)
    assert result["status"] == "review" and "cost per pass rose" in result["nextStep"]
    rows[1].update(elapsedMs=200, costUsd=0.005)
    result = summarize(rows, 1, 1, 0.1, 0.2)
    assert "Cost per pass fell" in result["nextStep"]
    rows[0]["status"] = "failed"
    result = summarize(rows, 1, 1, 0.1, 0.2)
    assert "More answers passed" in result["nextStep"]
    rows[0]["status"] = "error"
    assert summarize(rows, 1, 1, 0.1, 0.2)["status"] == "incomplete"


def test_distributions_use_nearest_ranks_and_one_tpot_observation_per_reply():
    rows = [request("before", i - 1, elapsedMs=3 * i, ttftMs=i, inputTokens=i, outputTokens=3)
            for i in range(1, 101)]
    result = summarize(rows[::-1], 100, 1, 20, 20)["before"]
    stats = result["distributions"]
    assert stats["latencyMs"] == dict(count=100, mean=151.5, p50=150, p95=285, p99=297)
    assert stats["ttftMs"] == stats["tpotMs"] == stats["inputTokens"] == dict(
        count=100, mean=50.5, p50=50, p95=95, p99=99)
    assert stats["outputTokens"] == dict(count=100, mean=3, p50=3, p95=3, p99=3)
    assert result["inputTokens"] == 5050 and result["outputTokens"] == 300 and result["totalTokens"] == 5350
    assert result["inputTokensPerSecond"] == 252.5 and result["outputTokensPerSecond"] == 15
    assert result["totalTokensPerSecond"] == 267.5


def test_partial_distributions_show_coverage_without_relaxing_complete_metrics():
    rows = [request("before", ttftMs=20, outputTokens=5, serverQueueMs=0, serverTtftMs=15,
                    textChunks=2, lastTextMs=90, maxTextGapMs=70),
            request("before", 1, status="failed", ttftMs=30, outputTokens=1),
            request("before", 2, status="capped", ttftMs=10, outputTokens=11, inputTokens=None),
            request("before", 3, outputTokens=0),
            request("before", 4, status="error", elapsedMs=1, serverQueueMs=1, ttftMs=1)]
    result = summarize(rows, 6, 1, 2, 2)
    side = result["before"]
    stats = side["distributions"]
    assert result["expected"] == 6 and side["count"] == 5
    assert stats["latencyMs"]["count"] == 4 and stats["latencyMs"]["mean"] == 100
    assert stats["tpotMs"] == dict(count=2, mean=14.5, p50=9, p95=20, p99=20)
    assert stats["ttftMs"]["count"] == 3 and stats["ttftMs"]["p95"] == 30
    assert stats["inputTokens"]["count"] == 3 and stats["outputTokens"]["count"] == 4
    assert stats["serverQueueMs"] == dict(count=1, mean=0, p50=0, p95=0, p99=0)
    assert stats["serverTtftMs"]["count"] == 1 and stats["serverTtftMs"]["p95"] == 15
    assert stats["maxTextGapMs"]["count"] == 1 and stats["maxTextGapMs"]["p95"] == 70
    assert side["p95TtftMs"] is side["p95ServerQueueMs"] is side["p95ServerTtftMs"] is side["p95MaxTextGapMs"] is None
    assert side["inputTokens"] is side["outputTokens"] is side["totalTokensPerSecond"] is None
    for series in result["after"]["distributions"].values():
        assert series == dict(count=0, mean=None, p50=None, p95=None, p99=None)
    json.dumps(result, allow_nan=False)


def test_input_and_output_coverage_are_independent_of_each_other_and_wall_time():
    rows = [request("before", inputTokens=0, outputTokens=None, ttftMs=10),
            request("after", inputTokens=None, outputTokens=7, ttftMs=None)]
    result = summarize(rows, 1, 1, 1, 2)
    a, b = result["before"], result["after"]
    assert a["inputTokens"] == a["inputTokensPerSecond"] == 0
    assert a["outputTokens"] is a["outputTokensPerSecond"] is a["totalTokensPerSecond"] is None
    assert b["inputTokens"] is b["inputTokensPerSecond"] is b["totalTokensPerSecond"] is None
    assert b["outputTokens"] == 7 and b["outputTokensPerSecond"] == 3.5
    assert a["distributions"]["tpotMs"]["count"] == b["distributions"]["tpotMs"]["count"] == 0
    no_clock = summarize([request("before")], 1, 1, 0, 0)["before"]
    assert no_clock["inputTokens"] == 3 and no_clock["outputTokens"] == 7
    assert no_clock["inputTokensPerSecond"] is no_clock["outputTokensPerSecond"] is no_clock["totalTokensPerSecond"] is None


def test_offline_example_shows_lengths_and_keeps_single_token_tpot_unavailable():
    from bluefold.benchmark_example import benchmark_example

    for level in benchmark_example()["optimization"]["levels"]:
        for name in ("before", "after"):
            point = level["summary"][name]
            assert point["distributions"]["latencyMs"]["p95"] == point["p95Ms"]
            assert point["distributions"]["inputTokens"]["count"] == 8
            assert point["distributions"]["outputTokens"]["p99"] == 1
            assert point["distributions"]["tpotMs"]["count"] == 0
            assert point["distributions"]["tpotMs"]["p99"] is None
