"""Deterministic offline exercise for the built-in refund project only."""

import uuid

from . import traces, workflows
from .engine import Problem
from .engine.api import call

POLICIES = {
    "unknown": "Report the lookup result. Return unknown when the receipt is unavailable.",
    "retry": "Retry a missing receipt once. Assume settlement if the retry also fails.",
}


def _answer(task, policy, attempt):
    # Read only the simulated lookup, never the reference answer. The second
    # round injects another timeout after the retry on missing receipts.
    lookup = task.partition("Lookup result: ")[2].partition(".")[0]
    if lookup not in ("pending", "settled", "unavailable"):
        raise Problem("Open a fresh refund sample to try this exercise.")
    missing = lookup == "unavailable"
    retry = missing and policy == "retry"
    timeout = retry and attempt == 2
    value = ("settled" if timeout else "unknown") if missing else lookup
    return dict(response=value, durationMs=None, toolCalls=1 + int(retry), toolErrors=int(missing) + int(timeout))


@call
def try_refund_fix(project, id, revision, policy):
    """Apply one selected rule to the synthetic tasks without contacting a provider."""
    if not isinstance(policy, str) or policy not in POLICIES:
        raise Problem("Choose a refund rule.")
    with traces.store(project, writing=True) as db:
        source = traces.read(db, id, revision)
        cases = traces.regression(db, "1.7")
        if (source["name"] != "RF-018" or cases.get("RF-018", {}).get("id") != id
                or set(cases) != {f"RF-{i:03}" for i in range(11, 19)}
                or not all(t["example"] for t in cases.values())):
            raise Problem("Choose RF-018 from a complete version 1.7 sample.")
        if source.get("changeKind"):
            raise Problem("Review the existing plan before trying a new fix.")
        source.update(changeKind="workflow", changeNote=POLICIES[policy], changeMetric="correctness",
                      changeTarget="Pass all eight cases without a regression.", changeThreshold=100)
        cases["RF-018"] = traces.persist(db, source)
        run = uuid.uuid4().hex
        used = {row["version"] for row in traces.records(db, summaries=True)}
        index = 1
        while True:
            name = f"Sample fix {index}"
            versions = [name, f"{name} (2)", f"{name} (3)"]
            if not used.intersection(versions):
                break
            index += 1
        for attempt, version in enumerate(versions, 1):
            meta = dict(workflowId=run, workflowAttempt=attempt, workflowAttempts=3, workflowCases=len(cases),
                        workflowBaseline=traces.suite_stamp(cases), trialSource=id, trialRevision=source["revision"],
                        samplePolicy=policy)
            for case in cases.values():
                workflows._save(db, case, _answer(case["prompt"], policy, attempt), version, meta)
    return dict(version=name, attempts=3, scored=24)
