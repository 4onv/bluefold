"""Exercise optional, explicitly approved harness drafts without a provider."""

import json

import pytest

from bluefold import agents, api, diagnosis, platforms, traces
from bluefold.engine import Problem

from .test_export_harness import CLAUDE_END, assistant, call, result
from .test_trace_readers import SECRET, stream
from .test_traces import label, ref


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("Unexpected discovery"))
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unapproved request"))
    text = stream(assistant("first", call("a"), input_tokens=20), result("a", True),
                  assistant("second", call("b"), input_tokens=40), result("b"),
                  assistant("third", call("c"), input_tokens=2048), result("c"),
                  assistant("fourth", call("d", "Agent")), result("d"), CLAUDE_END)
    t = api.import_trace(tmp_path, text, "PRIVATE_NAME", "PRIVATE_VERSION")
    with traces.store(tmp_path, writing=True) as db:
        record = traces.read(db, **ref(t))
        record["events"][0]["label"] = "PRIVATE_LABEL"
        record["notes"].append("PRIVATE_NOTE")
        t = traces.persist(db, record)
    return label(tmp_path, t, prompt="PRIVATE_TASK", expected="PRIVATE_GOLD", actual="PRIVATE_REPLY")


def request(project, case, finding="retry", op="limit_retries"):
    args = dict(**ref(case), finding=finding, op=op)
    packet = api.harness_draft_preview(project, **args)
    assert packet.keys() == {"message", "stamp"}
    return dict(**args, stamp=packet["stamp"], preview=packet["message"], agent="chosen", model="small", effort="low")


@pytest.mark.parametrize(("finding", "op", "value", "kind"), [
    ("retry", "limit_retries", 0, "integer"),
    ("repeated_success", "reuse_read_only", True, "boolean"),
    ("delegation", "limit_delegations", 1, "integer"),
    ("input_growth", "limit_history", 12, "integer"),
    ("retry", "append_instruction", "Keep the fallback when a retry fails.", "string"),
])
def test_selected_agent_receives_only_reviewed_structure_and_returns_unsaved_value(tmp_path, case, monkeypatch, finding, op, value, kind):
    args = request(tmp_path, case, finding, op)
    message = args["preview"]
    assert not any(secret in message for secret in ("PRIVATE_", SECRET, case["id"], str(tmp_path)))
    data = json.loads(message.split("\n\n")[-1])
    assert data["op"] == op and data["finding"] == finding
    assert data["runtime"] == "ok" and data["task"] == "fail" and not data["simulated"]
    selected = next(f for f in case["harnessDiagnostics"]["findings"] if f["code"] == finding)
    assert data["detail"] == selected["detail"]
    assert [s["step"] for s in data["steps"]] == [i + 1 for i in selected["steps"]]
    assert all(set(s) == {"step", "kind", "status"} for s in data["steps"])
    sent = []

    def ask(agent, preview, schema, *, model, effort, role, use, keep_out):
        assert (agent, model, effort, use) == ("chosen", "small", "low", "draft")
        assert role == diagnosis.ROLE and tmp_path in keep_out
        assert schema == diagnosis._object(value=dict(type=kind), rationale=diagnosis.TEXT)
        sent.append(preview)
        return {"answer": dict(value=value, rationale="Verify on the same suite.")}

    monkeypatch.setattr(agents, "ask", ask)
    draft = api.draft_harness(tmp_path, **args)
    assert sent == [message]
    assert draft == dict(patch=dict(schema=1, op=op, value=value), rationale="Verify on the same suite.")
    assert api.trace(tmp_path, case["id"]) == case


def test_approval_is_bound_to_evidence_and_operation_even_during_request(tmp_path, case, monkeypatch):
    args = request(tmp_path, case)
    for change in (dict(stamp=""), dict(preview="modified"), dict(finding="missing"), dict(op="append_instruction"),
                   dict(op="limit_history"), dict(op=[]), dict(finding=None), dict(revision=True), dict(model="--flag")):
        with pytest.raises(Problem):
            api.draft_harness(tmp_path, **(args | change))

    def ask(*a, **kw):
        label(tmp_path, case)
        return {"answer": dict(value=1, rationale="Try once.")}

    monkeypatch.setattr(agents, "ask", ask)
    with pytest.raises(Problem, match="changed") as exc:
        api.draft_harness(tmp_path, **args)
    assert exc.value.code == "not_ready"
    changed = api.trace(tmp_path, case["id"])
    current = request(tmp_path, changed)
    assert args["preview"] == current["preview"] and args["stamp"] != current["stamp"]


@pytest.mark.parametrize("reply", [
    None, {}, dict(value=1, rationale="valid", op="limit_history"),
    *(dict(value=1, rationale=s) for s in (" ", "bad\0", "x" * 1201, 1)),
    *(dict(value=v, rationale="valid") for v in (True, 1.0, "1", -1, 4, [], None)),
])
def test_agent_cannot_override_patch_shape_or_limits(tmp_path, case, monkeypatch, reply):
    args = request(tmp_path, case)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply})
    with pytest.raises(Problem) as exc:
        api.draft_harness(tmp_path, **args)
    assert exc.value.code == "agent_reply"
    assert api.trace(tmp_path, case["id"]) == case


@pytest.mark.skipif(platforms.WINDOWS, reason="The command agent requires WSL on Windows")
def test_sample_draft_through_configured_local_command(place, planner):
    api.example_traces(place)
    source = next(t for t in api.traces(place) if t["name"] == "RF-018" and t["version"] == "1.7")
    args = request(place, source)
    assert json.loads(args["preview"].split("\n\n")[-1])["simulated"]
    assert planner.prompts() == []
    planner.plan(dict(value=0, rationale="Check recoveries on the full suite."))
    draft = api.draft_harness(place, **(args | dict(agent="planner", effort=None, model=None)))
    assert draft["patch"] == dict(schema=1, op="limit_retries", value=0)
    prompt, = planner.prompts()
    assert args["preview"] in prompt and all(x not in prompt for x in ("RF-018", "503", source["id"]))
    assert api.trace(place, source["id"])["revision"] == source["revision"]


def test_existing_user_instruction_is_never_part_of_the_agent_request(tmp_path, case):
    patch = dict(schema=1, op="append_instruction", value="PRIVATE_INSTRUCTION")
    args = dict(**ref(case), finding="retry", patch=patch, metric="correctness", threshold=100)
    review = api.harness_optimization_preview(tmp_path, **args)
    planned = api.save_harness_optimization(tmp_path, **args, stamp=review["stamp"])
    preview = request(tmp_path, planned, op="append_instruction")["preview"]
    assert "PRIVATE_" not in preview and planned["id"] not in preview
