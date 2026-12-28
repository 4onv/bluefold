"""Decide whether observed grades can be attributed to an agent change.

Check identity and execution evidence come from the evaluator. Equality is
meaningful within a case only. Neither a label nor a matching state token
proves that an external program actually executed its check.
"""

from collections import defaultdict


def _identity(trace):
    check = trace.get("check")
    if not check or not check.get("id") or not check.get("fingerprint"):
        return None
    return check["id"], check["fingerprint"], check.get("kind", "other")


def _state(trace):
    return trace.get("state") or {}


def _compare(left, right, *, required=False):
    if left and right:
        return "same" if left == right else "different"
    return "unknown" if required or left or right else "none"


def group_attempts(cohorts):
    """Group once, keeping executions of different tasks independent."""
    by_case = defaultdict(list)
    for group in cohorts.values():
        for trace in group:
            by_case[trace["name"]].append(trace)
    return by_case


def group_issue(records):
    """Check any number of attempts for the same task in one linear scan per field."""
    identities = {_identity(t) for t in records}
    if len(identities - {None}) > 1:
        return "check_changed"
    if None in identities or not identities:
        return "check_unknown"
    state_check = next(iter(identities))[2] == "state"
    states = [_state(t) for t in records]
    if not state_check and not any(states):
        return None
    if not all(s.get("fingerprint") for s in states):
        return "state_missing"
    sources = {s.get("source") for s in states}
    if len(sources) != 1:
        return "source_changed"
    source = next(iter(sources))
    if source in ("replay", "simulation"):
        return source
    if source != "live":
        return "state_missing"
    runs = {s.get("runId") for s in states}
    if None in runs and len(runs) > 1:
        return "run_unconfirmed"
    if None not in runs and len(runs) != len(states):
        return "state_reused"
    if state_check:
        # Two attempts may contradict each other even when both states differ
        # from the initial observation. Ignore unknowns when checking agreement.
        grades = {}
        for trace, state in zip(records, states, strict=True):
            verdict = trace.get("verdict")
            if verdict in ("pass", "fail") and grades.setdefault(state["fingerprint"], verdict) != verdict:
                return "state_conflict"
    return None


def _pair(before, after):
    a, b = _identity(before), _identity(after)
    check = _compare(a, b, required=True)
    if check == "different":
        check = "changed"
    left, right = _state(before), _state(after)
    requires_state = any(k and k[2] == "state" for k in (a, b))
    state = _compare(left.get("fingerprint"), right.get("fingerprint"), required=requires_state)
    reason = group_issue((before, after))
    return dict(checkComparison=check, stateComparison=state, evidenceReason=reason)


def compare(before, after, attempts=()):
    """Only credit a change if the entire repeated job supports comparison."""
    selected = (before, after)
    # A stale or incomplete workflow is deliberately withheld from the cohort.
    missing = any(t.get("workflowAttempts", 1) > 1 and not any(
        a["id"] == t["id"] for a in attempts
    ) for t in selected)
    if not any(t.get("verdict") is not None or t.get("check") or t.get("state")
               for t in (*selected, *attempts)):
        return {"evidenceReason": "attempt_mismatch"} if missing else {}

    result = _pair(before, after)
    if missing and not result["evidenceReason"]:
        result["evidenceReason"] = "attempt_mismatch"
    if attempts:
        ids = {t["id"] for t in selected}
        others = [t for t in attempts if t["id"] not in ids]
        issue = group_issue([*selected, *others]) if others else None
        if issue == "check_changed" and result["checkComparison"] != "changed":
            result["attemptCheckChanged"] = True
        if issue and not result["evidenceReason"]:
            result["evidenceReason"] = "attempt_mismatch"
    if any(_state(t).get("source") == "replay" for t in (*selected, *attempts)):
        result["hasReplay"] = True
    return result
