"""Observed agreement and resource use across repeats of a single workflow job."""

from . import agent_metrics, traces, verification
from .engine import Problem


def _identity(trace, key, size):
    value = traces.field(trace.get(key), size, key)
    if value != trace[key]:
        raise Problem(f"Remove leading or trailing spaces from {key}")
    return value


def _task(trace):
    if trace.get("workflowEdited") or trace.get("trialEdited"):
        raise Problem("Run the workflow again to compare unedited results")
    if type(trace.get("example")) is not bool:
        raise Problem("Identify each task as a sample or a real case")
    for key in ("prompt", "expected", "actual"):
        traces.field(trace.get(key), 16000, key, multiline=True, optional=key == "actual")
    if traces.outcome(trace["expected"].strip(), trace["actual"].strip()) != trace.get("outcome"):
        raise Problem("The recorded task outcome does not match the answer")
    traces._answer_evidence(trace)  # Apply the same measurement limits as imported regression answers.
    calls, errors = trace.get("toolCalls"), trace.get("toolErrors")
    if type(calls) is not int or type(errors) is not int or not 0 <= errors <= calls < 2**53:
        raise Problem("Give valid tool call and error counts for each trace")
    return trace["prompt"], trace["expected"], trace["example"]


def _collect(attempts):
    job, tasks, outcomes = None, {}, {}
    seen, versions = set(), set()
    for index, attempt in enumerate(attempts, 1):
        if not isinstance(attempt, list) or not attempt:
            raise Problem("Each workflow attempt needs a complete list of traces")
        version, cases = None, {}
        for t in attempt:
            if not isinstance(t, dict) or type(t.get("workflowAttempt")) is not int or t["workflowAttempt"] != index:
                raise Problem("Order the workflow attempts by number starting at one")
            key = _identity(t, "id", 128)
            if key in seen:
                raise Problem("Each observation needs a distinct trace ID")
            seen.add(key)
            # A case can be deleted from every version. Check stored counts as
            # well as comparing the observed case names when metadata is present.
            rounds = t.get("workflowAttempts", len(attempts))
            if type(rounds) is not int or rounds != len(attempts):
                raise Problem("Compare all attempts from the original workflow job")
            count = t.get("workflowCases", len(attempt))
            if type(count) is not int or count != len(attempt):
                raise Problem("Each workflow attempt must contain all the original cases")
            run = (_identity(t, "workflowId", 128), t.get("workflowBaseline"), t.get("trialSource"), t.get("trialRevision"))
            if job is None:
                job = run
            if job != run:
                raise Problem("Choose attempts from a single workflow job")
            current = _identity(t, "version", 40)
            if version is None:
                version = current
            if current != version or current in versions:
                raise Problem("Each workflow attempt needs one distinct version")
            name = _identity(t, "name", 80)
            if name in cases:
                raise Problem("Each case must appear once per attempt")
            cases[name] = _task(t)
            outcomes.setdefault(name, []).append(t)
        versions.add(version)
        if index == 1:
            tasks = cases
        elif cases != tasks:
            raise Problem("Compare the same cases, inputs, reference answers and origins on every attempt")
    return outcomes


def summarize(attempts, *, baseline_checks=()):
    """Compare observed outcomes without assuming the attempts were independent.

    All three rates use the same fully judged, comparable cases. Comparable
    passes and failures establish instability even with a third unknown grade.
    Efficiency includes every attempt, including those with evidence gaps.
    """
    if not isinstance(attempts, list) or not 2 <= len(attempts) <= 5:
        raise Problem("Choose 2 to 5 workflow attempts")
    k = len(attempts)
    rows, passes = [], []
    checked = set(baseline_checks)
    for name, records in _collect(attempts).items():
        has_verdict = any(t.get("verdict") is not None for t in records)
        if has_verdict:
            checked.add(name)
        outcomes = [agent_metrics.checked_outcome(t, name in checked) for t in records]
        reason = verification.compare(records[0], records[1], records).get("evidenceReason")
        # Legacy jobs can omit every external grade required by their baseline.
        if name in checked and not has_verdict:
            reason = "check_unknown"
        unstable = not reason and "pass" in outcomes and "fail" in outcomes
        row = dict(name=name, outcomes=outcomes, unstable=unstable)
        if reason:
            row["evidenceReason"] = reason
        elif "unknown" not in outcomes:
            passes.append(outcomes.count("pass"))
        rows.append(row)
    rows.sort(key=lambda row: (not row["unstable"], row["name"]))
    eligible = len(passes)
    records = [trace for attempt in attempts for trace in attempt]
    metrics = agent_metrics.measurements(records, checked_cases=checked)
    for key in ("toolCalls", "toolErrors"):
        metrics[key] = sum(t[key] for t in records) if all(t.get(key + "Reported", True) for t in records) else None
    return dict(
        cases=len(rows), attempts=k, eligible=eligible, unscored=len(rows) - eligible,
        evidenceGaps=sum("evidenceReason" in row for row in rows),
        unstable=sum(row["unstable"] for row in rows), rows=rows, metrics=metrics,
        passAt1=sum(passes) / (eligible * k) if eligible else None,
        passAtK=sum(n > 0 for n in passes) / eligible if eligible else None,
        passAllK=passes.count(k) / eligible if eligible else None,
    )
