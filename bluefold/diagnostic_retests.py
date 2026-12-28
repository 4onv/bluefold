"""Summarize saved reproduction evidence without replaying a task or exposing its contents."""

import json
from collections import Counter

_LIMIT = 100

# Each retest has one control. Only paired runs can say anything about a change.
_CONTROLS = {
    "reproduced": ("Failure reproduced", "reproduced the failure", "Test one change alongside a fresh control."),
    "not_reproduced": ("Failure did not recur", "passed without the change", "Repeat the original workflow and check what varied before changing it."),
    "different_failure": ("Different failure", "failed differently", "Compare the new failure with the original before testing a change."),
    "passed": ("Control passed", "passed", None),
    "new_failure": ("New failure", "failed a previously passing case", "Investigate the new failure in the unchanged workflow first."),
    "inconclusive": ("Inconclusive retest", "lacked comparable evidence", "Repeat the control with the same checks and a complete result."),
}
_EFFECTS = {
    "passed_retest": ("The latest paired run passed with the change.", "Verify the change on the full regression suite before adopting it."),
    "still_fails": ("Both sides of the latest pair failed.", "Inspect the remaining failure before testing another change."),
    "still_passes": ("Both sides of the latest pair passed.", "Check for regressions on other cases."),
    "regressed": ("Only the changed run failed in the latest pair.", "Investigate the regression before adopting this change."),
    "inconclusive": ("The latest pair was inconclusive.", "Repeat both runs with the same check and fresh evidence."),
}
CHECK_GUIDANCE = {
    "check_changed": "Run both sides with the same check ID, logic and expected result.",
    "check_unknown": "Supply a matching check ID and fingerprint with each verdict.",
    "state_conflict": "The same recorded state received different verdicts. Review the check and read back each result again.",
    "state_missing": "Read back each result and supply the state source and fingerprint.",
    "state_reused": "Repeat each run with a fresh target and a distinct run ID.",
    "run_unconfirmed": "Include a distinct run ID with each state observation.",
    "replay": "Compare fresh live runs to rule out replay effects.",
    "simulation": "Check both runs against live results.",
    "source_changed": "Use the same live evidence source for both runs.",
    "attempt_mismatch": "Check for missing or inconsistent attempts and repeat the full run.",
}


def _difference(result):
    """Report an event number, never an alignment row, event label or tool input."""
    if "changeComparison" in result:
        steps = result["changeComparison"]["steps"]
        before, after = "control", "changed run"
    else:
        steps = result["originalComparison"]["steps"]
        before, after = "original", "control"
    index = steps["firstDifference"]
    if index is None:
        return None
    row = steps["rows"][index]
    if row["change"] == "removed":
        return f"The {after} first differs from the {before} by omitting step {row['before'] + 1}."
    if row["change"] == "added":
        detail = "added"
    else:
        detail = ", ".join(k.lower() for k in ("Kind", "Label", "Status", "Parent") if k in row["fields"])
    return f"The {after} first differs from the {before} at step {row['after'] + 1} ({detail})."


def _record(db, source, key):
    raw, = db.execute("SELECT record FROM reproductions WHERE id=? AND source=?", (key, source)).fetchone()
    return json.loads(raw)


def summarize(db, trace):
    """Review recent controls for this revision only. Ignore stale runs even when counting mixed evidence."""
    summary = dict(status="none", title="No retests yet", detail="No saved control for this case.", nextCheck=None,
                   count=0, total=0, stale=0, latestId=None, pairId=None, effect=None, mixedEffects=False, difference=None)
    if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reproductions'").fetchone():
        return summary

    source, revision = trace["id"], trace["revision"]
    runs, total = db.execute("""SELECT count(*), count(CASE WHEN json_extract(summary,'$.revision')=? THEN 1 END)
                                FROM reproductions WHERE source=?""", (revision, source)).fetchone()
    summary.update(total=total, stale=runs - total)
    if not total:
        if runs:
            summary.update(status="stale", title="Retests out of date", detail="All saved retests belong to an earlier revision.",
                           nextCheck="Retest the current revision without the change first.")
        return summary

    rows = db.execute("""SELECT id, json_extract(summary,'$.status'),
                             CASE WHEN json_extract(summary,'$.paired') THEN json_extract(record,'$.effect') END
                         FROM reproductions WHERE source=? AND json_extract(summary,'$.revision')=?
                         ORDER BY rowid DESC LIMIT ?""", (source, revision, _LIMIT)).fetchall()
    controls = Counter(status if status in _CONTROLS else "inconclusive" for _, status, _ in rows)
    pairs = [(key, effect if effect in _EFFECTS else "inconclusive") for key, _, effect in rows if effect]
    latest = rows[0][0]
    pair, effect = pairs[0] if pairs else (None, None)
    mixed = len({value for _, value in pairs}) > 1
    # Only load the latest record for each comparison. The rest can contain long event lists.
    run = _record(db, source, latest)
    comparison = None
    detail = " ".join(f"{n} control{'s' if n != 1 else ''} {_CONTROLS[key][1]}." for key, n in controls.items())
    if total > len(rows):
        detail = f"Latest {len(rows)} of {total} retests. {detail}"
    if effect:
        paired = run if pair == latest else _record(db, source, pair)
        comparison = paired["changeComparison"]
        detail += " " + _EFFECTS[effect][0]
        if effect in ("passed_retest", "regressed") and comparison["sameAnswer"] and comparison.get("stateComparison") == "different":
            detail += " The reply stayed the same while the recorded state changed."
    if mixed:
        detail += " Paired results varied."

    if len(controls) > 1:
        status, title = "mixed", "Mixed control results"
        next_check = "Repeat the same workflow without the change and check what varies between runs."
    else:
        status = next(iter(controls))
        title, _, next_check = _CONTROLS[status]
        if status == "inconclusive":
            next_check = CHECK_GUIDANCE.get(run["originalComparison"].get("evidenceReason"), next_check)
        elif mixed:
            next_check = "Repeat both runs with the same workflow and inspect what differs across pairs."
        elif status in ("reproduced", "passed") and effect:
            next_check = _EFFECTS[effect][1]
            if effect == "inconclusive":
                next_check = CHECK_GUIDANCE.get(comparison.get("evidenceReason"), next_check)

    return dict(summary, status=status, title=title, detail=detail, nextCheck=next_check, count=len(rows), latestId=latest,
                pairId=pair, effect=effect, mixedEffects=mixed, difference=_difference(run))
