"""Bounded, paired prompt tests on an approved regression suite. No project code runs."""

import json
import re
import uuid
from collections import defaultdict
from contextlib import contextmanager

from . import (
    agent_experiments,
    agents,
    diagnosis,
    experiment_results,
    experiments,
    platforms,
    traces,
)
from .engine import Problem
from .engine.api import call
from .engine.files import digest, home, now
from .repeats import judge
from .session_discovery import _directory

_ACTIVE = ("running", "stopping")


@contextmanager
def _lock(project, *, checking=False):
    # Profiles can share the same project. Lock its existing Eval directory descriptor
    # on POSIX, without creating, following or writing any project-supplied lock file.
    root = traces.folder(project).parent.resolve()
    with _directory(root, ("eval",)) as fd:
        if not isinstance(fd, int):  # Native Windows supports history only.
            yield True
            return
        try:
            platforms.lock_file(fd, blocking=False, shared=checking)
        except BlockingIOError:
            yield False
        else:
            yield True


def _exists(db):
    return db is not None and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_trials'").fetchone()


def _id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{32}", value):
        raise Problem("Choose a saved case or trial run")


def _free(db, versions):
    names = [name for version in versions for name in (version, version + " (control)")]
    marks = ",".join("?" for _ in names)
    if db.execute(f"SELECT 1 FROM traces WHERE json_extract(summary,'$.version') IN ({marks}) LIMIT 1", names).fetchone():
        raise Problem("A trial version already exists. Choose a different version prefix.")


def _preview(db, project, id, revision, current, version, max_trials, agent, model, effort):
    if type(max_trials) is not int or not 1 <= max_trials <= 5:
        raise Problem("Choose a limit of 1 to 5 paired trials")
    _id(id)
    version = traces.field(version, 26, "a version prefix")
    if traces.field(agent, 128, "an agent") != agent or agent == agents.FIXED:
        raise Problem("Choose an agent for the prompt tests")
    if model is not None and (traces.field(model, 256, "a model") != model or model.startswith("-")):
        raise Problem("Choose a model by name")
    if effort is not None and effort not in agents.LEVELS:
        raise Problem("Choose a supported effort")
    packet, source, _, _, _ = experiments._packet(db, id, revision, current, "suite")
    versions = [f"{version} #{number + 1}" for number in range(max_trials)]
    _free(db, versions)
    # Consume even a failed approval. A retry with no completed pairs still costs requests.
    previous = db.execute("SELECT id FROM research_trials WHERE source=? ORDER BY rowid DESC LIMIT 1", (id,)).fetchone() if _exists(db) else None
    stamp = digest([str(home().resolve()), str(traces.folder(project).resolve()), packet, versions, agent, model, effort, previous])
    preview = dict(packet, stamp=stamp, maxCalls=2 * max_trials, versions=versions,
                   baseline=source["version"], instruction=source["changeNote"])
    return preview, packet["stamp"]


@call
def research_trial_preview(project, id, revision, current, version, max_trials, agent, model=None, effort=None):
    """Preview both exact messages and a hard request limit without contacting a provider."""
    with traces.store(project) as db:
        return _preview(db, project, id, revision, experiments._current(current), version, max_trials, agent, model, effort)[0]


def _read(project, row):
    status, record = row
    if status in _ACTIVE:
        with _lock(project, checking=True) as free:
            if free:
                status = "interrupted"
    return dict(json.loads(record), status=status)


@call
def research_trials(project, source):
    """Local run summaries, newest first. Detailed answers live in the ordinary paired experiments."""
    _id(source)
    with traces.store(project) as db:
        if not _exists(db):
            return []
        rows = db.execute("SELECT status,record FROM research_trials WHERE source=? ORDER BY rowid DESC", (source,))
        runs = [_read(project, row) for row in rows]
        if any(run["trials"] for run in runs):
            _check_history(db, source, runs)
        return runs


def _check_history(db, source, runs):
    # Verify links against the same snapshot as the experiment index. In particular,
    # the version name alone can be reused after deleting an answer.
    versions = defaultdict(dict)
    original = None
    for item in traces.records(db, summaries=True):
        if item["use"] == "regression":
            versions[item["version"]][item["name"]] = item
        if item["id"] == source:
            original = item
    for run in runs:
        for trial in run["trials"]:
            record = experiment_results._read(db, trial["experimentId"])
            entry = agent_experiments._prompt(db, record, original, versions) if original else None
            if not entry or "experimentId" not in entry["ref"]:
                trial["stale"] = "answers"
            elif entry["status"] == "stale":
                trial["stale"] = "baseline"


def _save(db, run, status):
    record = json.dumps(run)
    updated = db.execute("UPDATE research_trials SET status=?,record=? WHERE id=?", (status, record, run["id"]))
    if not updated.rowcount:
        raise Problem("The source case was removed.", "not_found")
    if status not in _ACTIVE and run["trials"]:
        _check_history(db, run["source"], [run])
    return dict(run, status=status)


@call
def stop_research_trials(project, id):
    """Stop at the next request boundary. A pending pair will not be committed."""
    _id(id)
    with traces.store(project, writing=True) as db:
        row = _exists(db) and db.execute("SELECT status,record FROM research_trials WHERE id=?", (id,)).fetchone()
        if not row:
            raise Problem("This trial run is no longer available.", "not_found")
        run = _read(project, row)
        if run["status"] == "running":
            db.execute("UPDATE research_trials SET status='stopping' WHERE id=?", (id,))
            run["status"] = "stopping"
        return run


def _cancelled(db, run):
    row = db.execute("SELECT status FROM research_trials WHERE id=?", (run["id"],)).fetchone()
    return not row or row[0] != "running"


def _comparison(db, pair, source, inputs):
    record = experiment_results._read(db, pair["experimentId"])
    rows = list(experiment_results._rows(db, record))
    regressions = []
    for original, row in zip(inputs, rows, strict=True):
        control = row["change"] == "regressed"
        baseline = judge(original["outcome"], original.get("verdict")) == "pass" and row["candidate"]["outcome"] == "fail"
        if baseline or control:
            regressions.append(dict(name=row["name"], id=row["candidate"]["id"], baseline=baseline, control=control))
    return dict(**pair, regressions=regressions, baselineRegressed=sum(r["baseline"] for r in regressions),
                regressed=sum(r["control"] for r in regressions), unknown=sum(r["change"] == "unknown" for r in rows),
                controlPass=sum(r["control"]["outcome"] == "pass" for r in rows),
                candidatePass=sum(r["candidate"]["outcome"] == "pass" for r in rows),
                fixed=sum(r["change"] == "fixed" for r in rows),
                candidateId=next(r["candidate"]["id"] for r in rows if r["name"] == source["name"]))


def _execute(project, run, approved, current):
    def verified(db, index):
        snapshot = experiments._packet(db, run["source"], run["revision"], current, "suite")
        packet = snapshot[0]
        if packet["message"] != approved["message"] or packet["stamp"] != run["suiteStamp"]:
            raise Problem("The regression suite changed. Preview the trials again.", "not_ready")
        _free(db, approved["versions"][index:])
        return snapshot

    for index, version in enumerate(approved["versions"]):
        answers = []
        for part in ("before", "after"):
            with traces.store(project, writing=True) as db:
                if _cancelled(db, run):
                    return _save(db, run, "stopped")
                packet, _, inputs, _, _ = verified(db, index)
                run["calls"] += 1
                _save(db, run, "running")
            # No database held while waiting. Each arm sees only its own prompt and the same inputs.
            response = diagnosis._request(project, packet, run["suiteStamp"], approved["message"], run["agent"],
                                          run["model"], run["effort"], diagnosis.TRIAL_SCHEMA, "trial", part=part)
            answers.append(diagnosis._trial_answers(response["answers"], inputs))
        with traces.store(project, writing=True) as db:
            if _cancelled(db, run):
                return _save(db, run, "stopped")
            snapshot = verified(db, index)
            pair = experiments._save_pair(db, snapshot, current, "suite", version, run["agent"], run["model"], run["effort"], answers)
            trial = _comparison(db, pair, snapshot[1], snapshot[2])
            run = dict(run, trials=[*run["trials"], trial])
            status = "running"
            if trial["regressions"]:
                status = "regression"
            elif trial["unknown"]:
                status = "unknown"
            elif index + 1 == run["maxTrials"]:
                status = "completed"
            result = _save(db, run, status)
            if status != "running":
                return result


@call
def run_research_trials(project, id, revision, current, version, max_trials, agent, stamp, preview, model=None, effort=None):
    """Run a single approved batch and persist each complete pair before starting another."""
    platforms.require_training()
    current = experiments._current(current)
    with _lock(project) as exclusive:
        if not exclusive:
            raise Problem("A trial run is already active in this project.", "not_ready")
        with traces.store(project, writing=True) as db:
            approved, suite_stamp = _preview(db, project, id, revision, current, version, max_trials, agent, model, effort)
            if approved["stamp"] != stamp or approved["message"] != preview:
                raise Problem("The request changed. Preview the trials again before sending.", "not_ready")
            run = dict(id=uuid.uuid4().hex, source=id, revision=revision, agent=agent, model=model, effort=effort, createdAt=now(),
                       count=approved["count"], calls=0, maxTrials=max_trials, trials=[], error="",
                       suiteStamp=suite_stamp)
            db.execute("""CREATE TABLE IF NOT EXISTS research_trials (
                id TEXT PRIMARY KEY, source TEXT NOT NULL, status TEXT NOT NULL, record TEXT NOT NULL)""")
            db.execute("UPDATE research_trials SET status='interrupted' WHERE status IN ('running','stopping')")
            db.execute("INSERT INTO research_trials VALUES(?,?,'running',?)", (run["id"], id, json.dumps(run)))
        try:
            return _execute(project, run, approved, current)
        except (Problem, OSError) as error:
            # Keep completed results, but never persist provider diagnostics or an unmatched arm.
            with traces.store(project, writing=True) as db:
                row = db.execute("SELECT status,record FROM research_trials WHERE id=?", (run["id"],)).fetchone()
                if not row:
                    raise Problem("The source case was removed.", "not_found") from error
                last = json.loads(row[1])
                if row[0] == "stopping":
                    return _save(db, last, "stopped")
                last["error"] = "Check the agent and the saved plan, then preview a new run."
                if isinstance(error, Problem) and error.code == "not_ready":
                    last["error"] = "The plan or suite changed. Preview a new run."
                return _save(db, last, "error")
