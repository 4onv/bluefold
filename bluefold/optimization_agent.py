"""Let a selected agent propose one value for a reviewed harness experiment."""

import json

from . import diagnosis, optimization, traces
from .agent_metrics import checked_outcome
from .engine import Problem
from .engine.api import call
from .engine.files import digest
from .trace_review import STATUS, _choice

DRAFT = """Suggest a single value for the selected harness experiment. Use only the recorded
finding and its linked steps. Give a short rationale (up to 1200 characters) explaining the
observation, the risk and what to verify on the same tasks. An execution can succeed while
the answer is wrong. A repeated call or delegation may be necessary. Keep all existing checks,
permissions and required work. Never claim savings or that a change was applied or tested."""


def _rule(op, bounds):
    if op == "reuse_read_only":
        return "boolean", "Return true for reuse of matching, still-valid successful reads within this task."
    if op == "append_instruction":
        return "string", "Write one instruction to append in plain text (1 to 1000 characters)."
    unit = {
        "limit_retries": "additional attempts per eligible failed call",
        "limit_history": "recent optional messages per model request",
        "limit_delegations": "optional child launches per task",
    }[op]
    low, high = bounds
    return "integer", f"Choose a limit of {low} to {high} {unit}."


def _packet(project, id, revision, finding, op):
    with traces.store(project) as db:
        trace = traces.read(db, id, revision)
    selected, default = optimization.resolve(trace, finding, op)
    choice = optimization.choice(default)
    kind, rule = _rule(op, choice["bounds"])
    # Detail is generated locally from counts. Event labels, inputs, plans and
    # provider identifiers can contain private text and must stay out.
    steps = []
    for i in selected["steps"]:
        event = trace["events"][i]
        steps.append(dict(step=i + 1, kind=_choice(event["kind"], ("agent", "model", "tool", "message", "retrieval", "other")),
                          status=_choice(event["status"], STATUS)))
    data = dict(simulated=bool(trace["example"]), task=checked_outcome(trace), runtime=_choice(trace["status"], STATUS),
                finding=selected["code"], detail=selected["detail"], steps=steps, op=op)
    message = "\n".join((DRAFT, rule, choice["guard"], "", json.dumps(data, ensure_ascii=False, allow_nan=False)))
    schema = diagnosis._object(value=dict(type=kind), rationale=diagnosis.TEXT)
    return dict(message=message, stamp=digest([id, revision, finding, op, message])), schema


@call
def harness_draft_preview(project, id, revision, finding, op):
    """Review the exact redacted message locally before contacting a provider."""
    return _packet(project, id, revision, finding, op)[0]


@call
def draft_harness(project, id, revision, finding, op, stamp, preview, agent, model=None, effort=None):
    """Ask for one unsaved value. Only the user can choose the operation."""
    args = project, id, revision, finding, op
    packet, schema = _packet(*args)
    answer = diagnosis._request(project, packet, stamp, preview, agent, model, effort, schema, "draft")
    try:
        patch = optimization.validate_patch(dict(schema=1, op=op, value=answer["value"]))
        rationale = traces.field(answer["rationale"], 1200, "a rationale", multiline=True)
    except Problem as error:
        raise Problem(f"The agent returned an invalid draft. {error}", "agent_reply") from None
    if _packet(*args)[0] != packet:
        raise Problem("The evidence changed. Preview the request again.", "not_ready")
    return dict(patch=patch, rationale=rationale)
