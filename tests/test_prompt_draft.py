"""Focused drafts use only approved evidence and never make or modify a plan."""

import json

import pytest

from bluefold import agents, api, diagnosis, platforms, prompt_draft, traces
from bluefold.engine import Problem

from .test_traces import STREAM, label, ref

GOAL = "Avoid unsupported claims of success."
CURRENT = "Use one line.\nReport status."
ANSWER = dict(instruction="Use one line. Report unknown if no receipt is available.",
              rationale="A missing tool result might leave the status unsupported.",
              target="No unsupported success claims across the suite.", steps=[3, 4])


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("Unexpected discovery"))
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unapproved agent request"))


@pytest.fixture
def case(tmp_path):
    t = api.import_trace(tmp_path, STREAM, "PRIVATE_NAME", "PRIVATE_VERSION")
    return label(tmp_path, t, prompt="PRIVATE_TASK", expected="PRIVATE_GOLD", actual="PRIVATE_REPLY")


def approved(packet):
    return dict(agent="chosen", model="small", effort="low", preview=packet["message"], stamp=packet["stamp"])


def payload(packet):
    return json.loads(packet["message"].split("\n\n")[-1])


def test_draft_only_shares_selected_redacted_events_and_explicit_text(tmp_path, case, monkeypatch):
    planned = api.plan_trace_change(tmp_path, **ref(case), kind="tools", note="PRIVATE_CHANGE", target="PRIVATE_TARGET")
    with traces.store(tmp_path, writing=True) as db:
        t = traces.read(db, **ref(planned))
        t["events"][2]["label"] = "PRIVATE_TOOL"
        t["notes"].append("PRIVATE_NOTE")
        t["review"] = dict(finding="PRIVATE_REVIEW")
        traces.persist(db, t)
    original = api.trace(tmp_path, t["id"])
    opts = dict(**ref(t), goal=GOAL, current=CURRENT, finding="reply_after_error")
    packet = prompt_draft.draft_preview(tmp_path, **opts)
    assert set(packet) == {"message", "stamp", "count"} and packet["count"] == 2
    data = payload(packet)
    assert data["goal"] == GOAL and data["current"] == CURRENT
    assert data["task"] == "fail" and data["runtime"] == "ok"
    assert [f["code"] for f in data["findings"]] == ["reply_after_error"]
    assert data["findings"][0]["steps"] == [3, 4]
    assert data["events"] == [dict(step=3, kind="tool", status="error", durationMs=None),
                              dict(step=4, kind="message", status="ok", durationMs=None)]
    assert not any(x in packet["message"] for x in ("PRIVATE_", original["id"], str(tmp_path)))
    sent = []

    def ask(agent, message, schema, *, model, effort, role, use, keep_out):
        assert (agent, model, effort, use) == ("chosen", "small", "low", "draft")
        assert role == diagnosis.ROLE and tmp_path in keep_out
        assert schema == prompt_draft.SCHEMA
        sent.append(message)
        return {"answer": ANSWER}

    monkeypatch.setattr(agents, "ask", ask)
    assert prompt_draft.draft_prompt(tmp_path, **opts, **approved(packet)) == dict(ANSWER, steps=[2, 3])
    assert sent == [packet["message"]] and api.trace(tmp_path, t["id"]) == original


def test_sample_union_deduplicates_steps_and_selected_check_excludes_other_evidence(tmp_path, monkeypatch):
    api.example_traces(tmp_path)
    t = next(t for t in api.traces(tmp_path) if t["name"] == "RF-018" and t["version"] == "1.7")
    opts = dict(**ref(t), goal=GOAL)
    packet = prompt_draft.draft_preview(tmp_path, **opts)
    assert packet["count"] == 3
    assert [s["step"] for s in payload(packet)["events"]] == [3, 4, 6]
    assert payload(packet)["simulated"] and payload(packet)["current"] == ""
    assert "RF-018" not in packet["message"] and "503" not in packet["message"]
    monkeypatch.setattr(agents, "ask", lambda *args, **kw: {"answer": ANSWER})
    result = prompt_draft.draft_prompt(tmp_path, **opts, **approved(packet))
    assert result["steps"] == [2, 3]
    opts["finding"] = "reply_after_error"
    selected = prompt_draft.draft_preview(tmp_path, **opts)
    assert [s["step"] for s in payload(selected)["events"]] == [4, 6]
    with pytest.raises(Problem) as exc:
        prompt_draft.draft_prompt(tmp_path, **opts, **approved(selected))
    assert exc.value.code == "agent_reply"


def test_empty_findings_allow_only_empty_evidence(tmp_path, monkeypatch):
    t = api.import_trace(tmp_path, '{"type":"turn.completed"}', "PRIVATE", "v1")
    packet = prompt_draft.draft_preview(tmp_path, **ref(t), goal=GOAL)
    assert packet["count"] == 0
    assert payload(packet)["events"] == payload(packet)["findings"] == []
    assert payload(packet)["task"] == "unknown"
    params = dict(**ref(t), goal=GOAL, **approved(packet))
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": dict(ANSWER, steps=[1])})
    with pytest.raises(Problem):
        prompt_draft.draft_prompt(tmp_path, **params)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": dict(ANSWER, steps=[])})
    assert prompt_draft.draft_prompt(tmp_path, **params)["steps"] == []


def test_preview_rejects_invalid_or_missing_evidence_before_send(tmp_path, case):
    opts = dict(**ref(case), goal=GOAL)
    for field in (dict(finding="missing"), dict(finding=False), dict(goal=" "), dict(goal=None),
                  dict(goal="x" * 501), dict(current=2), dict(current="x" * 2001), dict(current="bad\0")):
        with pytest.raises(Problem):
            prompt_draft.draft_preview(tmp_path, **(opts | field))
    assert prompt_draft.draft_preview(tmp_path, **ref(case), goal="x" * 500, current="y" * 2000)


def test_approval_binds_exact_revision_goal_instruction_and_finding(tmp_path, case, monkeypatch):
    opts = dict(**ref(case), goal=GOAL, current=CURRENT)
    packet = prompt_draft.draft_preview(tmp_path, **opts)
    params = opts | approved(packet)
    for change in (dict(stamp=""), dict(preview="modified"), dict(goal="new"), dict(current="new"),
                   dict(finding="task_mismatch"), dict(revision=True), dict(model="--flag")):
        with pytest.raises(Problem):
            prompt_draft.draft_prompt(tmp_path, **(params | change))

    def ask(*a, **kw):
        api.plan_trace_change(tmp_path, **ref(case), kind="tools", note="Concurrent edit")
        return {"answer": ANSWER}

    with monkeypatch.context() as m:
        m.setattr(agents, "ask", ask)
        with pytest.raises(Problem, match="changed"):
            prompt_draft.draft_prompt(tmp_path, **params)
    changed = api.trace(tmp_path, case["id"])
    assert changed["changeNote"] == "Concurrent edit"
    now = prompt_draft.draft_preview(tmp_path, **ref(changed), goal=GOAL, current=CURRENT)
    assert now["message"] == packet["message"] and now["stamp"] != packet["stamp"]
    with pytest.raises(Problem, match="changed"):
        prompt_draft.draft_prompt(tmp_path, **(params | ref(changed)))


@pytest.mark.parametrize("reply", [
    None, {}, dict(ANSWER, extra="unexpected"), dict(ANSWER, instruction=" "),
    dict(ANSWER, instruction=CURRENT), dict(ANSWER, instruction="x" * 2001),
    dict(ANSWER, rationale="x" * 1201), dict(ANSWER, target="x" * 501), dict(ANSWER, target="bad\0"),
    *(dict(ANSWER, steps=steps) for steps in ([], None, [0], [1], [3, 3], [3.0], [True], ["4"], [[3]])),
])
def test_bad_draft_never_persists(tmp_path, case, monkeypatch, reply):
    opts = dict(**ref(case), goal=GOAL, current=CURRENT)
    packet = prompt_draft.draft_preview(tmp_path, **opts)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply})
    with pytest.raises(Problem) as exc:
        prompt_draft.draft_prompt(tmp_path, **opts, **approved(packet))
    assert exc.value.code == "agent_reply"
    assert api.trace(tmp_path, case["id"]) == case
