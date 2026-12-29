"""Verify a saved operating point against a second approved sweep."""

import json
import sqlite3

from .benchmark_optimization import OBJECTIVES, SIDES, rank
from .engine import Problem
from .engine.files import digest


def _grades(db, record, cases, repeats, levels):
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
            if (not isinstance(answer, dict) or answer.get("status") not in ("passed", "failed")
                    or (item, attempt) in point):
                raise Problem(problem)
            point[item, attempt] = answer["status"]
    except (sqlite3.DatabaseError, ValueError, TypeError, RecursionError):
        raise Problem(problem) from None
    passes = {}
    for key, outcomes in grades.items():
        index, side = key
        passed = {pair for pair, status in outcomes.items() if status == "passed"}
        if len(outcomes) != cases * repeats or len(passed) != levels[index]["summary"][side]["passed"]:
            raise Problem(problem)
        passes[key] = passed
    return passes


def _measure(db, record, choice, options):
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
            if point["passed"] and point[field] is None:
                raise Problem("The goal measurement is missing. Check request timing, usage and prices.")
            if options["maxTtftMs"] is not None and point["p95TtftMs"] is None:
                raise Problem("Some first-token times are missing. Check the streaming responses.")

    passes = _grades(db, record, cases, repeats, report["levels"])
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
            or any(original[k] != targets[k] for k in SIDES)
            or any(saved[k] != config[k] for k in (*SIDES, "version", "concurrency", "timeout", "warmup", "repeats"))
            or any(saved["optimization"][k] != options[k] for k in ("levels", "gpu", "stream"))):
        raise Problem("The workload, destinations, prices or run settings changed. Start a new optimization.")
    report = original["optimization"]
    reviewed = rank(options, report["levels"], report["complete"])
    choice = reviewed["recommendation"]
    if not choice:
        raise Problem("Choose a completed optimization with a recommendation under these limits.")
    sample, baseline, selected = _measure(db, original, choice, options)
    if not baseline <= selected:
        raise Problem("The original recommendation lost baseline passes. Run a fresh optimization.")
    if sample["reference"] is None:
        raise Problem("The original baseline lacks the measurement needed to verify this goal.")
    proof = digest([original, sorted(baseline), sorted(selected)])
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
    report = repeat["optimization"]
    point = report["levels"][options["levels"].index(choice["level"])]["summary"][choice["side"]]

    def advantage(sample):
        difference = sample["selected"] - sample["reference"]
        return difference if options["goal"] == "throughput" else -difference

    if lost:
        status, reason = "regressed", "The setting lost passes from the original recommendation or one of the baselines."
    elif point["reasons"]:
        status, reason = "regressed", "The setting missed the reviewed limits. " + " · ".join(point["reasons"])
    elif baseline != new_baseline:
        status, reason = "inconclusive", "The baseline passed different attempts. Check response stability before comparing."
    elif any(row["reference"] is None or row["selected"] is None for row in (first, second)):
        status, reason = "inconclusive", "The selected goal could not be measured against both baselines."
    elif advantage(first) > 0 and advantage(second) <= 0:
        status, reason = "regressed", "The setting no longer beats the baseline on the selected goal."
    elif report["recommendation"] != choice:
        status, reason = "changed", "The setting still meets the limits. A different configuration now ranks first."
    else:
        status = "confirmed"
        reason = "The same setting ranked first again and retained every previous pass."
        if advantage(first) > 0:
            reason += " It beat the baseline in both sweeps."
    return dict(result, status=status, reason=reason)
