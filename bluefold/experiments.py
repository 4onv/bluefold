"""Two independent prompt requests approved together, scored and saved atomically."""

import json
import uuid

from . import diagnosis, traces
from .engine import Problem
from .engine.api import call
from .engine.files import digest, now


def _packet(db, id, revision, current, scope):
    source, inputs, suite, missing = diagnosis._trial_inputs(db, id, revision, scope)
    if current == source["changeNote"]:
        raise Problem("The two instructions are identical. Change one before testing.")
    before = diagnosis._trial_message(current, inputs)
    after = diagnosis._trial_message(source["changeNote"], inputs)
    # The preview authorizes the pair. Only the individual messages go to the agent.
    message = f"Control\n\n{before}\n\nCandidate\n\n{after}"
    stamp = digest([id, revision, suite, scope, current, source["changeNote"]])
    packet = dict(message=message, stamp=stamp, count=len(inputs), before=before, after=after)
    return packet, source, inputs, suite, missing


def _current(text):
    return traces.field(text, 2000, "the current instruction", optional=True, multiline=True)


@call
def experiment_preview(project, id, revision, current="", scope="suite"):
    """Prepare the two exact requests locally, without prior answers, labels or private plan notes."""
    with traces.store(project) as db:
        packet, _, inputs, _, _ = _packet(db, id, revision, _current(current), scope)
        return dict(**packet, inputs=[t["prompt"] for t in inputs])


def _ref(trace):
    return dict(id=trace["id"], revision=trace["revision"])


@call
def run_experiment(project, id, revision, current, scope, version, stamp, preview, agent, model=None, effort=None):
    """Send one request per instruction. No partial result is written if a check or request fails."""
    current = _current(current)
    version = traces.field(version, 30, "a candidate version")
    control = version + " (control)"
    agent = traces.field(agent, 128, "an agent")
    if model is not None:
        model = traces.field(model, 256, "a model")

    def verified(db):
        snapshot = _packet(db, id, revision, current, scope)
        packet = snapshot[0]
        if stamp != packet["stamp"] or preview != packet["message"]:
            raise Problem("The inputs changed. Preview the experiment again before sending.", "not_ready")
        if db.execute("SELECT 1 FROM traces WHERE json_extract(summary,'$.version') IN (?,?) LIMIT 1", (control, version)).fetchone():
            raise Problem("A control or candidate version already exists. Choose a new version.")
        return snapshot

    answers = []
    for part in ("before", "after"):
        # Never hold the database open during an agent call. The first call's
        # answers stay local, and a baseline edit blocks sending the second.
        with traces.store(project) as db:
            packet, _, inputs, _, _ = verified(db)
        response = diagnosis._request(project, packet, stamp, preview, agent, model, effort, diagnosis.TRIAL_SCHEMA, "trial", part=part)
        answers.append(diagnosis._trial_answers(response["answers"], inputs))

    with traces.store(project, writing=True) as db:
        return _save_pair(db, verified(db), current, scope, version, agent, model, effort, answers)


def _save_pair(db, snapshot, current, scope, version, agent, model, effort, answers):
    """Keep both arms and the paired comparison in the caller's transaction."""
    _, source, inputs, suite, missing = snapshot
    id, revision = source["id"], source["revision"]
    control = version + " (control)"
    key = uuid.uuid4().hex
    cases = [dict(baseline=_ref(t)) for t in inputs]
    for arm, name, rows in (("control", control, answers[0]), ("candidate", version, answers[1])):
        for case, original, row in zip(cases, inputs, rows, strict=True):
            saved = traces.save_answer(db, original, name, row, simulation=True,
                                       trial_source=(id, revision), experiment=(key, arm))
            case[arm] = _ref(saved)
    record = dict(id=key, agent=agent, model=model, effort=effort, createdAt=now(), source=id, revision=revision,
                  baseline=source["version"], control=control, version=version, current=current,
                  instruction=source["changeNote"], scope=scope, cases=cases, stamp=suite)
    db.execute("INSERT INTO experiments(id,source,record) VALUES(?,?,?)", (key, id, json.dumps(record)))
    return dict(experimentId=key, control=control, version=version, scored=len(cases), missing=missing)
