"""Run static inspection and assistant advice with no agent credentials or app execution."""

import json
import os

import pytest

from bluefold import agent_discovery as discovery
from bluefold import agents, platforms
from bluefold.engine import Problem

GRAPH = """from langgraph.graph import StateGraph
from langchain_core.tools import tool
from pathlib import Path
workflow = StateGraph(dict).compile()
if __name__ == "__main__":
    Path(__file__).with_name("UNEXPECTED").touch()
    workflow.invoke({"text": "PRIVATE_PAYLOAD"})
"""


def test_rank_actual_python_entry_and_keep_selected_scope(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unapproved assistant call"))
    tmp_path = tmp_path / "source"
    (tmp_path / "src").mkdir(parents=True)
    source = tmp_path / "src" / "PRIVATE_START.py"
    source.write_text(GRAPH)
    (tmp_path / "main.py").write_text("from agents import Agent, Runner\nRunner.run_sync()")
    (tmp_path / "requirements.txt").write_text("opentelemetry-sdk==1.6\n# crewai\nprivate-lib\n")
    (tmp_path / "package.json").write_text(
        '{"scripts":{"test":"@openai/agents"},"devDependencies":{"@langfuse/client":"*"}}'
    )
    report = discovery.inspect_agent_project(str(tmp_path))
    assert report["detected"] == "langchain" and report["entries"] == ["src/PRIVATE_START.py", "main.py"]
    assert report["root"] == str(tmp_path.resolve()) and report["scanned"] == 4 and not report["truncated"]
    assert report["entryAdapters"] == ["langchain", "openai-agents"]
    assert report["telemetry"] == ["OpenTelemetry", "Langfuse"]
    assert report["frameworks"] == ["LangGraph", "LangChain", "OpenAI Agents SDK"]
    assert report == discovery.inspect_agent_project(tmp_path)
    direct = discovery.inspect_agent_project(str(source))
    assert direct["entries"] == ["PRIVATE_START.py"] and direct["root"] == str(source.parent.resolve())
    assert direct["frameworks"] == ["LangGraph", "LangChain"] and not direct["telemetry"]
    assert not (source.parent / "UNEXPECTED").exists()
    assert "PRIVATE_PAYLOAD" not in json.dumps(report)
    source.write_text(GRAPH.replace("PRIVATE_PAYLOAD", "EDITED"))
    assert report["stamp"] != discovery.inspect_agent_project(tmp_path)["stamp"]


@pytest.mark.parametrize(
    ("filename", "content", "detected", "frameworks", "telemetry"),
    [
        (
            "pyproject.toml",
            '[project]\ndependencies=["openai_agents[voice]>=0.1", "langsmith"]',
            "openai-agents",
            ["OpenAI Agents SDK"],
            ["LangSmith"],
        ),
        ("pyproject.toml", '[tool.poetry.dependencies]\nlanggraph="*"', "langchain", ["LangGraph"], []),
        (
            "requirements.txt",
            "google-adk==0.1\nopeninference-instrumentation-langchain",
            "otel",
            ["Google ADK"],
            ["OpenInference"],
        ),
        (
            "package.json",
            '{"dependencies":{"@openai/agents":"latest","@opentelemetry/api":"1"}}',
            "openai-agents",
            ["OpenAI Agents SDK"],
            ["OpenTelemetry"],
        ),
        (
            "app.ts",
            'import { StateGraph } from "@langchain/langgraph";\nimport "@opentelemetry/sdk-node";',
            "langchain",
            ["LangGraph"],
            ["OpenTelemetry"],
        ),
        ("app.js", 'const sdk = require("@anthropic-ai/claude-agent-sdk")', "custom", ["Claude Agent SDK"], []),
        ("run.py", "from agents import Runner\nRunner.run_sync()", "openai-agents", ["OpenAI Agents SDK"], []),
        (
            "app.py",
            "from google import adk\nimport llama_index\nfrom anthropic import Anthropic",
            "custom",
            ["Google ADK", "LlamaIndex"],
            [],
        ),
        ("custom.py", "my_agent.respond()", "custom", [], []),
        ("main.py", 'print("from agents import Runner")\n# import langgraph', "custom", [], []),
        (
            "app.py",
            GRAPH
            + "from openinference.instrumentation.langchain import LangChainInstrumentor\nLangChainInstrumentor().instrument()",
            "otel",
            ["LangGraph", "LangChain"],
            ["OpenInference"],
        ),
    ],
)
def test_dependency_evidence_and_prefer_active_tracing(tmp_path, filename, content, detected, frameworks, telemetry):
    tmp_path = tmp_path / "source"
    tmp_path.mkdir()
    (tmp_path / filename).write_text(content)
    result = discovery.inspect_agent_project(tmp_path)
    assert (result["detected"], result["frameworks"], result["telemetry"]) == (detected, frameworks, telemetry)
    assert result["entries"] == ([filename] if filename.endswith(".py") else [])


def test_ignored_private_files_links_and_malformed_inputs(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "agent.py").write_text(GRAPH)
    for sub in (".hidden", "node_modules", "vendor", "env", ".venv", "__pycache__"):
        (root / sub).mkdir()
        (root / sub / "agent.py").write_text(GRAPH)
    (root / ".env").write_text("SECRET=langgraph")
    (root / ".env.py").write_text(GRAPH)
    if os.name != "nt":
        (root / "script.py").symlink_to(outside / "agent.py")
        (root / "sub").symlink_to(outside, target_is_directory=True)
        os.mkfifo(root / "pipe.py")
        for path in (root / "script.py", root / "sub", root / "pipe.py"):
            with pytest.raises(Problem):
                discovery.inspect_agent_project(path)
    report = discovery.inspect_agent_project(root)
    assert not report["frameworks"] and not report["entries"] and report["scanned"] == 0
    (root / "broken.py").write_text("from langgraph import")
    (root / "package.json").write_text("invalid json")
    (root / "pyproject.toml").write_text("invalid toml")
    (root / "binary.py").write_bytes(b"\xff\xff")
    (root / "huge.py").write_text(GRAPH + "#" * discovery._MAX_FILE)
    (root / "run.py").write_text("print(1)")
    report = discovery.inspect_agent_project(root)
    assert report["truncated"] and report["entries"] == ["run.py"]
    for path in (
        None,
        "",
        123,
        [],
        "relative",
        "//server/share",
        root / "..",
        root / "broken.py",
        root / "huge.py",
        root / ".env.py",
        tmp_path / "missing",
    ):
        with pytest.raises(Problem):
            discovery.inspect_agent_project(path)


def test_inspection_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, "_MAX_FILES", 2)
    for name in ("main.py", "app.py", "agent.py"):
        (tmp_path / name).write_text("print('test')")
    report = discovery.inspect_agent_project(tmp_path)
    assert report["truncated"] and report["scanned"] == 2


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(platforms, "require_training", lambda: None)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unapproved assistant call"))
    folder = tmp_path / "PRIVATE_REPOSITORY"
    folder.mkdir()
    (folder / "PRIVATE_NAME.py").write_text(GRAPH)
    (folder / "requirements.txt").write_text("PRIVATE_PACKAGE==1.0")
    return folder


def test_preview_consent_and_stale_approval(project, monkeypatch):
    before = discovery.setup_preview(project)
    assert "PRIVATE" not in before["prompt"] and str(project) not in before["prompt"]
    assert json.loads(before["prompt"].split("\n\n")[-1])["entries"][0] == dict(
        index=1,
        main=True,
        graph=True,
        starts=True,
        tracing=False,
        direct=False,
        frameworks=["LangGraph", "LangChain"],
        telemetry=[],
    )
    for approval in (False, 1, "true"):
        with pytest.raises(Problem):
            discovery.suggest_setup(project, before["stamp"], "selected", approved=approval)
    source = project / "PRIVATE_NAME.py"
    source.write_text(GRAPH + "# edited")
    with pytest.raises(Problem, match="changed"):
        discovery.suggest_setup(project, before["stamp"], "selected", approved=True)
    packet = discovery.setup_preview(project)
    assert packet["prompt"] == before["prompt"] and packet["stamp"] != before["stamp"]
    sent = []

    def ask(agent, prompt, schema, *, keep_out, model, effort, **kwargs):
        assert agent == "selected" and model == "local" and effort == "low" and project.resolve() in keep_out
        sent.append(prompt)
        if len(sent) == 2:
            source.write_text(GRAPH)
        return {"answer": {"adapter": "langchain", "entry": 1, "reason": "Verify one callback."}}

    monkeypatch.setattr(agents, "ask", ask)
    args = dict(path=project, stamp=packet["stamp"], agent="selected", model="local", effort="low", approved=True)
    assert discovery.suggest_setup(**args) == {
        "adapter": "langchain",
        "entry": "PRIVATE_NAME.py",
        "reason": "Verify one callback.",
    }
    with pytest.raises(Problem, match="changed"):
        discovery.suggest_setup(**args)
    assert sent == [packet["prompt"], packet["prompt"]]


@pytest.mark.parametrize(
    "reply",
    [
        None,
        {},
        {"command": "run this"},
        *({"adapter": "langchain", "entry": index, "reason": "Verify"} for index in (False, -1, "script.py", 1.0, 2)),
        *({"adapter": "langchain", "entry": 1, "reason": reason} for reason in ([], "", "bad\0", "x" * 801)),
        {"adapter": "shell", "entry": 1, "reason": "Verify"},
        {"adapter": "langchain", "entry": 1, "reason": "Verify", "extra": 1},
    ],
)
def test_assistant_cannot_override_selection(project, monkeypatch, reply):
    packet = discovery.setup_preview(project)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply})
    with pytest.raises(Problem) as exc:
        discovery.suggest_setup(project, packet["stamp"], "selected", approved=True)
    assert exc.value.code == "agent_reply"


@pytest.mark.skipif(platforms.WINDOWS, reason="Command assistants require WSL")
def test_configured_assistant_no_python_script(place, planner):
    src = place / "PRIVATE_REPO"
    src.mkdir()
    (src / "package.json").write_text('{"dependencies":{"@langchain/langgraph":"latest"}}')
    packet = discovery.setup_preview(src)
    planner.plan(dict(adapter="custom", entry=0, reason="Check for a local exporter."))
    assert not planner.prompts()
    result = discovery.suggest_setup(src, packet["stamp"], "planner", approved=True)
    assert result["entry"] is None and result["adapter"] == "custom"
    (message,) = planner.prompts()
    assert packet["prompt"] in message and "PRIVATE" not in message


def test_uses_starter_script_instead_of_graph_definition(tmp_path):
    (tmp_path / "graph.py").write_text("from langgraph.graph import StateGraph\napp = StateGraph(dict).compile()")
    (tmp_path / "start.py").write_text("from graph import app\napp.invoke({})")
    report = discovery.inspect_agent_project(tmp_path)
    assert report["entries"][:2] == ["start.py", "graph.py"]
    assert report["entryAdapters"][:2] == ["langchain", "langchain"]


def test_node_dependencies_do_not_override_custom_python_entry(tmp_path):
    (tmp_path / "main.py").write_text("print(1)")
    (tmp_path / "package.json").write_text('{"dependencies":{"@langchain/langgraph":"latest"}}')
    report = discovery.inspect_agent_project(tmp_path)
    assert report["frameworks"] == ["LangGraph"]
    assert report["detected"] == "custom"
