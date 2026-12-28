"""Bring a developer's own labelled agent results into the regression workflow."""

from . import traces
from .engine import Problem
from .engine.files import digest
from .repeats import judge


def import_run(project, version, answers):
    """Only save known answer fields. An answer does not imply any runtime events."""
    version = traces.field(version, 40, "a new version")
    if not isinstance(answers, list) or not 1 <= len(answers) <= 5000:
        raise Problem("Give 1 to 5,000 labelled results.")
    with traces.store(project, writing=True) as db:
        if next(traces.records(db, version=version, summaries=True), None):
            raise Problem("That version already exists. Choose a new one.")
        # Index once for the whole batch, including inputs exported and later removed.
        training_ids = set()
        training_inputs = {key for key, in db.execute("SELECT question FROM exported")}
        for t in traces.records(db, "train"):
            training_ids.add(t["name"])
            training_inputs.add(traces.question(t["prompt"]))
        simulated = None
        seen = set()
        focus = {}
        counts = dict.fromkeys(("pass", "fail", "unknown"), 0)
        for i, row in enumerate(answers, 1):
            try:
                if not isinstance(row, dict) or "trial" in row:
                    raise Problem("Use one result per task. Import repeated trials in Check repeatability.")
                origin = row.get("simulated", False)
                if type(origin) is not bool or (simulated is not None and origin != simulated):
                    raise Problem("Use a boolean simulated flag. Keep real and simulated results in separate versions.")
                simulated = origin
                name = traces.field(row.get("id"), 80, "a case ID")
                if name != row["id"] or name in seen:
                    raise Problem("Use unique case IDs without surrounding whitespace.")
                seen.add(name)
                prompt = traces.field(row.get("prompt"), 16000, "a task input", multiline=True)
                expected = traces.field(row.get("expected"), 16000, "an expected answer", multiline=True)
                if name in training_ids or traces.question(prompt) in training_inputs:
                    raise Problem("Keep cases and inputs used for training out of regression.")
                old = dict(name=name, example=simulated, prompt=prompt, expected=expected)
                saved = traces.save_answer(db, old, version, row)
                result = judge(saved["outcome"], saved.get("verdict"))
                counts[result] += 1
                focus.setdefault(result, saved["id"])
            except Problem as error:
                raise Problem(f"Result {i} · {error}") from None
    return dict(version=version, counts=counts, focus=next(focus[k] for k in ("fail", "unknown", "pass") if k in focus))


def contrast(project, id, revision):
    """Find a passing counterexample to a blanket change, using only the same version and origin."""
    with traces.store(project) as db:
        case = traces.read(db, id, revision)
        if case["use"] != "regression" or not case["actual"] or case.get("capped") or case["actual"] == case["expected"]:
            return None
        count = 0
        control = None
        for other in traces.records(db, "regression", case["version"]):
            if other["example"] != case["example"] or other["actual"] != case["actual"] or other.get("capped"):
                continue
            if other["expected"] == case["expected"]:
                count += 1
            elif control is None and judge(other["outcome"], other.get("verdict")) == "pass":
                control = {k: other[k] for k in ("id", "name", "prompt")}
        return dict(affected=count, control=control)


def review_stamp(rows, closing=None):
    # Closing a plan advances the source by one revision. Store no extra task IDs or text.
    return digest(sorted((t["id"], t["revision"] + (t["id"] == closing)) for t in rows))


def mark_reviewed(rows, decisions):
    """Deprioritize prior failures only while the entire approved comparison is intact."""
    versions, workflows = {}, {}
    for t in rows:
        if t["use"] == "regression":
            versions.setdefault(t["version"], {})[t["name"]] = t
            if t.get("workflowId"):
                workflows.setdefault(t["workflowId"], []).append(t)
    for entry in decisions:  # newest first
        suite = entry.get("suite", {})
        if entry["decision"] != "keep" or suite.get("evidence", {}).get("status") != "review":
            continue
        before = versions.get(entry["source"]["version"], {})
        after = versions.get(entry["candidate"]["version"], {})
        candidate = after.get(entry["candidate"]["name"])
        if not candidate or not before:
            continue
        cohort = workflows.get(candidate.get("workflowId"), []) if suite["evidence"].get("repeats") else []
        baseline = []
        if suite.get("efficiency", {}).get("beforeAttempts", 1) > 1:
            baseline = workflows.get(next(iter(before.values())).get("workflowId"), [])
        matched = [*before.values(), *after.values(), *baseline, *cohort]
        # An older review compared external grades without checking which rules ran.
        # Preserve its history but leave the failure visible for a fresh comparison.
        if "evidenceGaps" not in suite and any(t.get("verdict") is not None for t in matched):
            continue
        if review_stamp(matched) != suite.get("reviewStamp"):
            continue
        for name, t in before.items():
            if name in after and not t.get("changeKind") and judge(t["outcome"], t.get("verdict")) == "fail":
                t.setdefault("reviewedWith", after[name]["id"])
