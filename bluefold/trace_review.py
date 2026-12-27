"""Ask one of the user's agents for a read-only second opinion on a trace."""

import json
from itertools import chain

from . import agents, platforms
from .engine import Problem
from .engine.files import home

ROLE = "You review agent runtime traces. Use only the supplied observations. Never use tools or take action. Reply only with the requested JSON."
QUESTION = """Review this redacted trace. Give one short sentence per field.
finding: a directly observed fact. Runtime status and a tool's status are separate from task outcome. An unknown outcome stays unknown.
hypothesis: one possible explanation, or say what cannot be inferred. Inputs, outputs and tool names are hidden.
nextCheck: a concrete, read-only check for an engineer. Never suggest replaying a production action.
evidence: one to eight distinct step numbers from the supplied steps that support the finding.
Step and parent numbers start at 1. Times are relative, in milliseconds. Gaps indicate omitted steps."""
TEXT = ("finding", "hypothesis", "nextCheck")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [*TEXT, "evidence"],
    "properties": {
        **{key: {"type": "string"} for key in TEXT},
        "evidence": {"type": "array", "items": {"type": "integer"}},
    },
}
STATUS = ("ok", "error")
MAX_STEPS = 128


def _choice(value, allowed):
    return value if type(value) is str and value in allowed else "unknown"


def _number(value):
    return value if type(value) in (int, float) and 0 <= value < 2**53 else None


def _indices(events):
    """Bound the prompt for long traces, preserving both ends and prioritizing failed calls."""
    count = len(events)
    if count <= MAX_STEPS:
        return range(count)
    keep = {0, count - 1}
    errors = [i for i, e in enumerate(events) if e.get("status") == "error"]
    neighbours = (j for i in errors for j in (i - 1, i + 1) if 0 <= j < count)
    for i in chain(errors, neighbours, range(count - 1, -1, -1)):
        keep.add(i)
        if len(keep) == MAX_STEPS:
            break
    return sorted(keep)


def _message(trace):
    events = trace.get("events") if isinstance(trace, dict) else None
    if not isinstance(events, list) or not 1 <= len(events) <= 5000 or not all(isinstance(e, dict) for e in events):
        raise Problem("Choose a trace with 1 to 5,000 recorded steps")
    steps = []
    for i in _indices(events):
        event = events[i]
        parent = event.get("parent")
        parent = parent + 1 if type(parent) is int and 0 <= parent < len(events) and parent != i else None
        steps.append(
            dict(
                step=i + 1,
                parent=parent,
                kind=_choice(event.get("kind"), ("agent", "model", "tool", "message", "retrieval", "other")),
                status=_choice(event.get("status"), STATUS),
                startMs=_number(event.get("startMs")),
                durationMs=_number(event.get("durationMs")),
            )
        )
    data = dict(
        source=_choice(trace.get("source"), ("codex", "otlp", "claude", "bluefold")),
        status=_choice(trace.get("status"), STATUS),
        outcome=_choice(trace.get("outcome"), ("pass", "fail")),
        durationMs=_number(trace.get("durationMs")),
        inputTokens=_number(trace.get("inputTokens")),
        outputTokens=_number(trace.get("outputTokens")),
        omitted=len(events) - len(steps),
        steps=steps,
    )
    return QUESTION + "\n\n" + json.dumps(data, allow_nan=False), {s["step"] for s in steps}


def preview(trace: dict) -> str:
    """The exact user message. No agent, server or account is consulted."""
    return _message(trace)[0]


def _validated(answer, shown):
    if not isinstance(answer, dict) or answer.keys() != SCHEMA["properties"].keys():
        raise Problem("The agent did not return a complete trace review", "agent_reply")
    for key in TEXT:
        value = answer[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 1200 or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
            raise Problem(f"The agent did not return a short explanation for {key}", "agent_reply")
    refs = answer["evidence"]
    if (
        not isinstance(refs, list)
        or not 1 <= len(refs) <= 8
        or any(type(i) is not int or i not in shown for i in refs)
        or len(set(refs)) != len(refs)
    ):
        raise Problem("The agent must cite one to eight different steps from the preview", "agent_reply")
    return {**{key: answer[key].strip() for key in TEXT}, "evidence": refs}


def review(trace: dict, agent: str, model: str | None = None, effort: str | None = None, *, project=None, check=lambda: None) -> dict:
    """Make a single request. A suggestion can never change a recorded outcome or run a tool here."""
    platforms.require_training()
    if not isinstance(agent, str) or not agent.strip() or agent == agents.FIXED:
        raise Problem("Choose an agent or a model server to review this trace")
    if model is not None and (not isinstance(model, str) or model.startswith("-") or "\x00" in model):
        raise Problem("Choose a model by name")
    prompt, shown = _message(trace)
    keep_out = [home()]
    if project:
        keep_out.append(project)
    result = agents.ask(agent, prompt, SCHEMA, model=model, keep_out=keep_out, check=check, effort=effort, role=ROLE, use="review")
    return _validated(result["answer"], shown)
