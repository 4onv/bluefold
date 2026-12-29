"""No account or model is used. Only the approved runtime metadata can leave the app."""

import json
import os
import sys

import pytest

from bluefold import agents, api, platforms, trace_review
from bluefold.engine import Problem

from .test_agents import FAKE, called
from .test_traces import STREAM

TRACE = {
    "name": "private agent",
    "source": "otlp",
    "status": "ok",
    "inputTokens": 853,
    "outputTokens": 42,
    "durationMs": 117.7,
    "outcome": "fail",
    "notes": ["private review"],
    "prompt": "private question",
    "events": [
        {"kind": "agent", "label": "private name", "status": "ok", "durationMs": 117.7},
        {"kind": "tool", "label": "private data", "status": "error", "parent": 0, "startMs": 10.3, "output": "private details"},
        {"kind": "message", "label": "private answer", "status": "ok", "parent": 0},
    ],
}
ANSWER = {
    "finding": "A tool failed before a message was recorded.",
    "hypothesis": "The agent may have omitted an error check.",
    "nextCheck": "Compare the tool receipt with the final message.",
    "evidence": [2, 3],
}


@pytest.fixture(autouse=True)
def stub_platform(monkeypatch):
    """Exercise stubbed review paths on every host. The native Windows gate is tested separately."""
    monkeypatch.setattr(platforms, "WINDOWS", False)


def data(trace):
    message = trace_review.preview(trace)
    assert "private" not in message
    return json.loads(message.split("\n\n")[-1])


def test_preview_has_no_free_text(monkeypatch):
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("Preview consulted the agent list"))
    shown = data(TRACE)
    assert shown["source"] == "otlp" and shown["status"] == "ok" and shown["outcome"] == "fail"
    assert shown["inputTokens"] == 853 and shown["durationMs"] == 117.7
    assert shown["steps"][1] == dict(step=2, kind="tool", parent=1, status="error", startMs=10.3, durationMs=None)
    event = dict(kind="private", status=["private"], parent=True, durationMs="private", startMs=float("inf"))
    hidden = data(dict(TRACE, source={"private": True}, status="private", outcome="private", durationMs=float("nan"), events=[event]))
    assert hidden["source"] == hidden["status"] == hidden["outcome"] == "unknown"
    assert hidden["durationMs"] is None
    assert hidden["steps"] == [dict(step=1, kind="unknown", parent=None, status="unknown", startMs=None, durationMs=None)]


def test_prompt_size_and_evidence_for_a_long_trace(monkeypatch):
    events = [TRACE["events"][0]] * 5000
    events[200] = TRACE["events"][1]
    trace = dict(TRACE, events=events)
    shown = data(trace)
    assert shown["omitted"] == 5000 - trace_review.MAX_STEPS
    steps = [s["step"] for s in shown["steps"]]
    assert steps == sorted(steps) and steps[:4] == [1, 200, 201, 202] and steps[-1] == 5000
    monkeypatch.setattr(agents, "ask", lambda *args, **kwargs: {"answer": ANSWER})
    with pytest.raises(Problem, match="steps from the preview"):
        trace_review.review(trace, "codex")


@pytest.mark.parametrize("trace", [None, {}, {"events": []}, {"events": [None]}, {"events": [{}] * 5001}])
def test_empty_or_invalid_trace(trace):
    with pytest.raises(Problem, match="recorded steps"):
        trace_review.preview(trace)


def test_review_uses_the_preview_and_does_not_modify_the_trace(place, monkeypatch):
    def ask(id, prompt, schema, *, model, effort, role, use, keep_out, check):
        assert (id, model, effort, use) == ("claude", "small", "low", "review")
        assert role == trace_review.ROLE and schema == trace_review.SCHEMA
        assert prompt == trace_review.preview(TRACE)
        assert place in keep_out and place / "home" in keep_out
        assert check() == "running"
        return {"answer": ANSWER}

    monkeypatch.setattr(agents, "ask", ask)
    start = json.dumps(TRACE)
    assert trace_review.review(TRACE, "claude", "small", "low", project=place, check=lambda: "running") == ANSWER
    assert json.dumps(TRACE) == start


@pytest.mark.parametrize(
    "reply",
    [
        "ok",
        None,
        [],
        {},
        dict(ANSWER, nextCheck=""),
        dict(ANSWER, outcome="pass"),
        dict(ANSWER, hypothesis="x" * 1201),
        dict(ANSWER, finding=7),
        dict(ANSWER, finding="\ud800"),
        *(dict(ANSWER, evidence=refs) for refs in ([4], [0], [True], [1.0], [1, 1], [], [[1]], ["1"], 2)),
    ],
)
def test_unusable_reply_is_rejected(monkeypatch, reply):
    monkeypatch.setattr(agents, "ask", lambda *args, **kwargs: {"answer": reply})
    with pytest.raises(Problem) as exc:
        trace_review.review(TRACE, "codex")
    assert exc.value.code == "agent_reply"


def test_fixed_model_and_windows_guards(monkeypatch):
    monkeypatch.setattr(agents, "ask", lambda *args, **kwargs: pytest.fail("Unexpected request"))
    for agent, model in [("fixed", None), ("codex", "--flag"), ("", None), (["claude"], None)]:
        with pytest.raises(Problem):
            trace_review.review(TRACE, agent, model)
    monkeypatch.setattr(platforms, "WINDOWS", True)
    assert data(TRACE)
    with pytest.raises(Problem, match="WSL2") as err:
        trace_review.review(TRACE, "claude")
    assert err.value.code == "not_supported"


@pytest.mark.parametrize("id", agents.AGENTS)
def test_builtin_roles_do_not_leak_across_calls(id, tmp_path, monkeypatch):
    program = tmp_path / id
    program.touch()
    monkeypatch.setattr(agents, "text_of", lambda *args: (0, "--output-format --approval-mode" if id == "gemini" else ""))
    for role in (trace_review.ROLE, agents.ROLE):
        folder = tmp_path / ("eval" if role == trace_review.ROLE else "train")
        folder.mkdir()
        message = trace_review.preview(TRACE)
        options = {"role": role} if role == trace_review.ROLE else {}
        argv, text, _ = agents.AGENTS[id]["ask"](str(program), folder, message, trace_review.SCHEMA, None, **options)
        if id == "antigravity":
            text = json.loads(text)["message"]["content"]
        assert message in text and message not in " ".join(argv)
        actual = argv[argv.index("--system-prompt") + 1] if id == "claude" else text.split("\n\n")[0]
        assert actual == role


@pytest.mark.skipif(sys.platform == "win32", reason="Agent CLIs require WSL 2 on Windows")
@pytest.mark.parametrize("id", ["claude", "codex"])
def test_the_chosen_model_and_effort_reach_the_program(id, tmp_path, monkeypatch):
    """From the API to the command line of the program, next to the role of a review."""
    folder = tmp_path / "bin"
    folder.mkdir()
    program = folder / id
    program.write_text(FAKE.format(python=sys.executable, folder=str(folder), answer=dict(ANSWER, evidence=[1])))
    program.chmod(0o700)
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", str(folder) + os.pathsep + os.environ["PATH"])
    project = tmp_path / "project"
    trace = api.import_trace(project, STREAM, "refund", "v1")
    preview = api.trace_message(project, trace["id"])
    saved = api.review_trace(project, trace["id"], trace["revision"], id, preview, "some-model", "low")
    seen = called(folder, id)
    argv = seen["argv"]
    assert argv[argv.index("--model") + 1] == "some-model" and argv[argv.index("--effort") + 1] == "low"
    assert trace_review.ROLE in (argv if id == "claude" else [seen["text"].split("\n\n")[0]])
    assert (saved["review"]["agent"], saved["review"]["model"]) == (id, "some-model")
    (asked,) = api.agent_questions()["agents"]
    assert (asked["agent"], [u["use"] for u in asked["uses"]]) == (id, ["review"])


@pytest.mark.parametrize("id", ["ollama", "lmstudio", "llamacpp"])
def test_local_review_server(monkeypatch, id):
    def talk(address, body, key, seconds):
        assert agents.local(address) and body["model"] == "small"
        role, question = body["messages"]
        assert role["content"] == trace_review.ROLE
        assert trace_review.preview(TRACE) in question["content"]
        assert "private" not in json.dumps(body)
        message = {"content": json.dumps(ANSWER)}
        return {"message": message} if id == "ollama" else {"choices": [{"message": message}]}

    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.setattr(agents, "served", lambda *args: ["big", "small"])
    monkeypatch.setattr(agents, "talk", talk)
    assert trace_review.review(TRACE, id, "small") == ANSWER


@pytest.mark.skipif(sys.platform == "win32", reason="Native Windows supports preview only")
def test_own_command(planner, place):
    planner.plan(ANSWER)
    assert trace_review.review(TRACE, "planner", project=place) == ANSWER
    (sent,) = planner.prompts()
    assert trace_review.ROLE in sent and agents.ROLE not in sent
    assert trace_review.preview(TRACE) in sent and "private" not in sent
