"""Local workflow from provider history to Monitor. All source files are synthetic."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from bluefold import api, traces
from bluefold.engine import Problem


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(tmp_path))
    for variable in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / ".bluefold"))


def session(home, index=1, folder="repo"):
    path = home / ".codex/sessions/2026/12/26" / f"rollout-test-{index}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        dict(type="session_meta", payload=dict(cwd="/personal/" + folder, id="private-session")),
        dict(type="event_msg", payload=dict(type="task_started")),
        dict(type="response_item", payload=dict(type="function_call", name="private-tool", arguments="private-text", call_id="private-id")),
        dict(type="event_msg", payload=dict(type="exec_command_end", call_id="private-id", exit_code=1)),
        dict(type="event_msg", payload=dict(type="task_complete", last_agent_message="private-reply")),
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path


def keys(project=None):
    return [s["id"] for s in api.discover_sessions("codex", project)["sessions"]]


def test_preview_is_transient_import_is_structural_and_dedup_preserves_labels(tmp_path):
    source = session(tmp_path)
    original = source.read_bytes()
    snapshot, = keys()
    preview = api.preview_session("codex", snapshot)
    assert api.projects() == [] and not (tmp_path / "Bluefold").exists()
    assert "private-" not in json.dumps(preview)
    result = api.import_sessions("codex", [snapshot], new_project="Lab", name="Checkout", version="v1")
    project = result["project"]
    trace_id, = result["ids"]
    assert result["added"] == 1 and project == api.projects()[0]["folder"]
    assert source.read_bytes() == original
    trace = api.trace(project, trace_id)
    assert all(trace[key] == value for key, value in preview.items())
    assert trace["status"] == "ok" and trace["outcome"] == "unknown" and trace["toolErrors"] == 1
    db = (tmp_path / "Bluefold/Lab/eval/traces.sqlite3").read_bytes()
    assert all(item not in db for item in [b"private-", b"rollout-test", b"/personal/", b"repo"])
    assert api.discover_sessions("codex", project)["sessions"][0]["traceId"] == trace_id
    labelled = api.label_trace(project, trace_id, trace["revision"], "Task", "expected", "wrong", "regression")
    repeated = api.import_sessions("codex", [snapshot], project=project, version="v2")
    assert repeated == result | {"added": 0}
    assert api.trace(project, trace_id) == labelled
    assert api.discover_sessions("codex", tmp_path / "Other")["sessions"][0]["traceId"] is None
    api.remove_trace(project, trace_id, labelled["revision"])
    assert api.discover_sessions("codex", project)["sessions"][0]["traceId"] is None
    assert api.import_sessions("codex", [snapshot], project=project)["ids"] != [trace_id]


def test_changed_during_review_aborts_entire_import_without_creating_destination(tmp_path):
    first = session(tmp_path)
    session(tmp_path, 2)
    ids = keys()
    api.preview_session("codex", ids[0])
    with first.open("ab") as file:
        file.write(b'{"type":"turn_context"}\n')
    with pytest.raises(Problem, match="changed"):
        api.import_sessions("codex", ids, new_project="Stale")
    assert api.projects() == [] and not (tmp_path / "Bluefold").exists()


def test_batch_requires_one_group_and_one_destination(tmp_path):
    session(tmp_path)
    session(tmp_path, 2, "other")
    ids = keys()
    for options in ({}, {"project": "here", "new_project": "other"}, {"new_project": "Fresh", "version": " "},
                    {"new_project": "Fresh", "name": "One"}, {"new_project": "Fresh"}):
        with pytest.raises(Problem):
            api.import_sessions("codex", ids, **options)
    assert api.projects() == []


def test_concurrent_import_and_rollback(tmp_path, monkeypatch):
    session(tmp_path)
    session(tmp_path, 2)
    ids = keys()
    project = str(tmp_path / "study")
    with monkeypatch.context() as ctx:
        persist = traces.persist
        calls = []

        def fail_second(db, trace):
            if calls:
                raise Problem("Disk full")
            calls.append(trace)
            return persist(db, trace)

        ctx.setattr(traces, "persist", fail_second)
        with pytest.raises(Problem, match="Disk full"):
            api.import_sessions("codex", ids, project=project)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(lambda _: api.import_sessions("codex", ids, project=project), range(2))
    assert sorted([a["added"], b["added"]]) == [0, 2]
    assert a["ids"] == b["ids"] == [t["id"] for t in api.traces(project)]
