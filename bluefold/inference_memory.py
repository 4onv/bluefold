"""Reuse only verified, matching inference experiments from the current project."""

from . import benchmark_verification, gpu_experiment
from .engine import Problem


def _scope(record, settings):
    """A serving note may describe a deployment change, so require it to match too."""
    config = record["config"]
    return (record["source"], record["before"], record["after"], config["before"], config["after"],
            config.get("gpuReference"), config.get("gpuHypothesis"), config.get("gpuSignals"), config.get("version"),
            config["repeats"], config["warmup"], config["timeout"], config["concurrency"],
            {key: value for key, value in settings.items() if key != "levels"})


def _result(record, check):
    base, selected = check["repeat"]["reference"], check["repeat"]["selected"]
    gain = None
    if base and selected is not None and check["choice"]["level"] != record["config"]["concurrency"]:
        direction = 1 if check["goal"] in ("throughput", "goodput") else -1
        value = direction * (selected - base) / base * 100
        if -1e9 <= value <= 1e9:
            gain = round(value, 2)
    return dict(id=record["id"], level=check["choice"]["level"], status=check["status"],
                goal=check["goal"], changePct=gain, reason=check["reason"],
                pattern=check.get("hypothesis", {}).get("status"))


def recall(db, record, report):
    """Bound history work. A previous ranking never overwrites a fresh benchmark."""
    from .benchmarks import _record, get

    config = record["config"]
    reference = config.get("gpuReference")
    if (not config.get("gpuHypothesis") or not reference or record["state"] != "done" or not report["complete"]
            or gpu_experiment.hardware(record, record, reference)["status"] != "matched"):
        return
    scope = _scope(record, report["settings"])
    matches, covered, counted = [], set(), set()
    for key, raw in db.execute("SELECT id, record FROM inference_benchmarks ORDER BY rowid DESC LIMIT 40"):
        if key == record["id"]:
            continue
        try:
            other = _record(key, raw)
            settings = other["config"]
            source = settings.get("confirmOf")
            if (not source or source in counted or other["state"] != "done"
                    or scope != _scope(other, settings["optimization"])):
                continue
            original = get(db, source)
            other["optimization"] = benchmark_verification.review(db, other, settings["optimization"])
            check = benchmark_verification.compare(db, original, other)
            if check["hardware"]["status"] != "matched":
                continue
            matches.append(_result(other, check))
            counted.add(source)
            if check["status"] in ("confirmed", "regressed", "changed"):
                covered.update(settings["optimization"]["levels"])
            if len(matches) == 5:
                break
        except (Problem, AttributeError, ValueError, KeyError, TypeError, IndexError, ArithmeticError):
            continue  # Removed, incomplete or edited evidence cannot steer another experiment.
    if not matches:
        return
    memory = report["memory"] = dict(trials=matches)
    probe = report.get("refinement")
    if probe and probe["level"] in covered:
        memory["alreadyMeasured"] = probe["level"]
        report.pop("refinement")
