"""Verify a saved operating point against a second approved sweep."""

import json
import math
import sqlite3
from copy import deepcopy

from .benchmark_metrics import goodput, tpot
from .benchmark_optimization import MAXIMIZE, OBJECTIVES, SIDES, rank
from .engine import Problem
from .engine.files import digest


def _requests(db, record, cases, repeats, levels, *, tokens=False):
    """Read the entire sweep once. Each load occupies a contiguous block of attempts."""
    problem = "Some saved grades are missing or inconsistent. Run a fresh optimization."
    grades = {(i, side): {} for i in range(len(levels)) for side in SIDES}
    try:
        rows = db.execute("SELECT item, attempt, side, answer FROM benchmark_answers WHERE benchmark=?", (record["id"],))
        for item, slot, side, raw in rows:
            if (type(item) is not int or not 0 <= item < cases or type(slot) is not int
                    or not 0 <= slot < repeats * len(levels) or side not in SIDES):
                raise Problem(problem)
            index, attempt = divmod(slot, repeats)
            answer = json.loads(raw)
            point = grades[index, side]
            if not isinstance(answer, dict) or (item, attempt) in point:
                raise Problem(problem)
            point[item, attempt] = {k: answer.get(k) for k in ("status", "elapsedMs", "ttftMs")}
            if tokens:
                point[item, attempt]["outputTokens"] = answer.get("outputTokens")
    except (sqlite3.DatabaseError, ValueError, TypeError, RecursionError):
        raise Problem(problem) from None
    return grades


def _grades(db, record, cases, repeats, levels, observations=None):
    problem = "Some saved grades are missing or inconsistent. Run a fresh optimization."
    passes = {}
    if observations is None:
        observations = _requests(db, record, cases, repeats, levels)
    for key, outcomes in observations.items():
        index, side = key
        if any(row["status"] not in ("passed", "failed") for row in outcomes.values()):
            raise Problem(problem)
        passed = {pair for pair, row in outcomes.items() if row["status"] == "passed"}
        if len(outcomes) != cases * repeats or len(passed) != levels[index]["summary"][side]["passed"]:
            raise Problem(problem)
        passes[key] = passed
    return passes


def review(db, record, options, *, stale=False, observations=None):
    """Recompute individual timing budgets from saved requests on a private copy of the report."""
    saved = record["optimization"]
    levels = deepcopy(saved["levels"])
    repeats, cases = record["config"]["repeats"], len(record["names"])
    expected = cases * repeats
    complete = saved["complete"] and record["state"] == "done" and record["done"] == record["total"]
    rows = {}
    if complete and not stale and [row["level"] for row in levels] == options["levels"]:
        try:
            rows = observations if observations is not None else _requests(
                db, record, cases, repeats, levels, tokens=options.get("maxTpotMs") is not None)
        except Problem:
            # Other goals can still display their original aggregate measurements.
            pass
    reference = {k for k, r in rows.get((0, "before"), {}).items() if r["status"] == "passed"}
    for index, level in enumerate(levels):
        summary = level["summary"]
        for side in SIDES:
            point = summary[side]
            observed = rows.get((index, side), {})
            passed = {k for k, r in observed.items() if r["status"] == "passed"}
            if (summary["expected"] != expected or len(passed) != point["passed"]
                    or expected - len(passed) != point["failed"]
                    or reference - passed != {(r["case"], r["attempt"]) for r in point["lost"]}):
                observed = {}
            values = goodput(observed.values(), options, expected, point.get("activeSeconds"))
            if values["goodputPerSecond"] is not None and point.get("requestsPerSecond") != expected / point["activeSeconds"]:
                values = goodput([], options, expected, None)
            point.update(values)
            if options.get("maxTpotMs") is not None:
                times = [tpot(r) for r in observed.values()]
                point["p95TpotMs"] = (sorted(times)[math.ceil(.95 * expected) - 1]
                                      if len(times) == expected and None not in times else None)
            else:
                point.pop("missedTpot", None)
            if options["goal"] == "goodput" and values["goodputPerSecond"] is not None:
                # Apply aggregate eligibility to the same set of requests as the per-request budgets.
                for key, field in (("elapsedMs", "p95Ms"), ("ttftMs", "p95TtftMs")):
                    times = sorted(r[key] for r in observed.values() if r[key] is not None)
                    point[field] = times[math.ceil(.95 * expected) - 1] if len(times) == expected else None
    return rank(options, levels, complete)


def _measure(db, record, choice, options, observations=None):
    """Match grades by case and local attempt, even when the selected load changes."""
    report = record.get("optimization")
    if (record["state"] != "done" or record["done"] != record["total"] or not report or not report["complete"]
            or [r["level"] for r in report["levels"]] != options["levels"]):
        raise Problem("Verification needs two complete sweeps at the same loads.")
    repeats = record["config"]["repeats"]
    cases = len(record["names"])
    expected = cases * repeats
    field = OBJECTIVES[options["goal"]]
    for row in report["levels"]:
        for side in SIDES:
            point = row["summary"][side]
            if point["passed"] + point["failed"] != expected:
                raise Problem("Every measured request needs a grade. Check request errors and output limits.")
            if (point["passed"] or options["goal"] == "goodput") and point[field] is None:
                raise Problem("The goal measurement is missing. Check request timing, usage and prices.")
            if options.get("maxTpotMs") is not None and point.get("p95TpotMs") is None:
                raise Problem("TPOT needs streaming and two or more reported output tokens per reply.")
            if options["maxTtftMs"] is not None and point["p95TtftMs"] is None:
                raise Problem("Some first-token times are missing. Check the streaming responses.")

    passes = _grades(db, record, cases, repeats, report["levels"], observations)
    index = options["levels"].index(choice["level"])
    selected = report["levels"][index]["summary"][choice["side"]]
    reference = report["levels"][0]["summary"]["before"]
    sample = dict(reference=reference[field], selected=selected[field], passed=selected["passed"], expected=expected)
    return sample, passes[0, "before"], passes[index, choice["side"]]


def source(db, original, config, targets, workload):
    """Bind approval to the original evidence. Only the locally reviewed limits may differ."""
    options = config["optimization"]
    saved = original["config"]
    if (original["source"] != workload or not original.get("optimization")
            or saved.get("gpuReference") != config.get("gpuReference")
            or saved.get("gpuHypothesis") != config.get("gpuHypothesis")
            or saved.get("gpuSignals") != config.get("gpuSignals")
            or any(original[k] != targets[k] for k in SIDES)
            or any(saved[k] != config[k] for k in (*SIDES, "version", "concurrency", "timeout", "warmup", "repeats"))
            or any(saved["optimization"][k] != options[k] for k in ("levels", "gpu", "stream"))):
        raise Problem("The workload, destinations, prices or run settings changed. Start a new optimization.")
    report = original["optimization"]
    observations = None
    if options["goal"] == "goodput" or options.get("maxTpotMs") is not None:
        observations = _requests(db, original, len(original["names"]), saved["repeats"], report["levels"],
                                 tokens=options.get("maxTpotMs") is not None)
        reviewed = review(db, original, options, observations=observations)
    else:
        # Retain the original proof format for existing saved verifications.
        reviewed = rank(options, deepcopy(report["levels"]), report["complete"])
    original = dict(original, optimization=dict(report, levels=reviewed["levels"]))
    choice = reviewed["recommendation"]
    if not choice:
        raise Problem("Choose a completed optimization with a recommendation under these limits.")
    sample, baseline, selected = _measure(db, original, choice, options, observations)
    if not baseline <= selected:
        raise Problem("The original recommendation lost baseline passes. Run a fresh optimization.")
    if sample["reference"] is None:
        raise Problem("The original baseline lacks the measurement needed to verify this goal.")
    evidence = [original, sorted(baseline), sorted(selected)]
    if observations is not None:
        # Equal percentiles and totals can conceal a different set of late replies.
        evidence.append([sorted(point.items()) for point in observations.values()])
    proof = digest(evidence)
    return dict(choice=choice, proof=proof), (sample, baseline, selected)


def compare(db, original, repeat):
    config = repeat["config"]
    options = config["optimization"]
    evidence, (first, baseline, selected) = source(db, original, config, repeat, repeat["source"])
    if evidence != repeat.get("verificationSource"):
        raise Problem("The original evidence changed. Verify a fresh optimization.")
    choice = evidence["choice"]
    second, new_baseline, retained = _measure(db, repeat, choice, options)
    lost = (baseline | selected | new_baseline) - retained
    result = dict(choice=choice, goal=options["goal"], original=first, repeat=second,
                  lost=[dict(case=i, attempt=a) for i, a in sorted(lost)])
    if reference := config.get("gpuReference"):
        from . import gpu_experiment

        result["hardware"] = gpu_experiment.hardware(original, repeat, reference)
        if code := config.get("gpuHypothesis"):
            if result["hardware"]["status"] == "matched":
                result["hypothesis"] = gpu_experiment.replay(original, repeat, code, reference, config.get("gpuSignals"))
            else:
                result["hypothesis"] = dict(status="inconclusive", reason="First verify the same GPU at every load.")
    report = repeat["optimization"]
    point = report["levels"][options["levels"].index(choice["level"])]["summary"][choice["side"]]

    # GPU hypothesis sweeps measure two repeats of the same endpoint at each load.
    # A faster arm at the baseline load is timing variation, not a new operating point.
    shared = bool(config.get("gpuHypothesis"))
    same_load = shared and choice["level"] == options["levels"][0]
    best = report["recommendation"]

    def advantage(sample):
        difference = sample["selected"] - sample["reference"]
        return difference if options["goal"] in MAXIMIZE else -difference

    if lost:
        status, reason = "regressed", "The setting lost passes from the original recommendation or one of the baselines."
    elif point["reasons"]:
        status, reason = "regressed", "The setting missed the reviewed limits. " + " · ".join(point["reasons"])
    elif baseline != new_baseline:
        status, reason = "inconclusive", "The baseline passed different attempts. Check response stability before comparing."
    elif any(row["reference"] is None or row["selected"] is None for row in (first, second)):
        status, reason = "inconclusive", "The selected goal could not be measured against both baselines."
    elif not same_load and advantage(first) > 0 and advantage(second) <= 0:
        status, reason = "regressed", "The setting no longer beats the baseline on the selected goal."
    elif best != choice and not (shared and best and best["level"] == choice["level"]):
        status, reason = "changed", "The setting still meets the limits. A different configuration now ranks first."
    else:
        status = "confirmed"
        reason = "The same setting ranked first again and retained every previous pass."
        if same_load:
            reason = ("Baseline concurrency ranked first in both sweeps. Both arms used the same settings. "
                      "Their timing differences do not show a gain over baseline.")
        elif advantage(first) > 0:
            reason += " It beat the baseline in both sweeps."
    return dict(result, status=status, reason=reason)
