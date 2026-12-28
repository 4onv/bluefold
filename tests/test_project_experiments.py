"""One local project, multiple views. Organization does not mutate any evidence."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from bluefold import api, computers
from bluefold.engine import Problem, tasks
from bluefold.engine.files import write_json
from bluefold.engine.project import Project


def run_record(place, state="finished"):
    project = Project(place)
    with project.lock():
        name = project.next_run()
        project.folder(name).mkdir(parents=True)
        project.add("created", name, tool="trl", method="sft", userNote="PRIVATE_note", model="PRIVATE_model")
        project.add("state", name, state=state, reason="PRIVATE_problem")
        project.add("answered", name, part="practice", rows=8, matches=7, note="PRIVATE_score")
    return name


def organize(project, item, action):
    return api.organize_experiment(project, item["id"], item["stamp"], action)


def find(project, kind):
    item, = [x for x in api.project_experiments(project) if x["kind"] == kind]
    return item


def test_shared_registry_without_execution_or_content(place, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Opening the registry must not start or resume any work.")
    monkeypatch.setattr(tasks, "begin", forbidden)
    monkeypatch.setattr(computers, "going", forbidden)
    assert api.project_experiments(place) == []
    assert not (place / "eval").exists()
    name = run_record(place)
    training = find(place, "run")
    assert training["status"] == "review" and "7 of 8" in training["detail"]
    assert training["ref"] == dict(run=name)
    assert not (place / "eval").exists()
    api.example_traces(place)
    ref = api.diagnosis_groups(place, "1.7", example=True)[0]["cases"][0]
    api.plan_trace_change(place, **ref, kind="tools", note="PRIVATE_plan")
    report = api.inference_preview(place, "1.7", "1.8")
    saved = api.save_inference_comparison(place, "1.7", "1.8", report["stamp"])
    before = api.traces(place)
    runs = (place / "history.jsonl").read_bytes()
    items = api.project_experiments(place)
    assert {x["workspace"] for x in items} == {"agent", "training", "inference"}
    assert len(items) == 3 and len({x["id"] for x in items}) == 3
    assert "PRIVATE_" not in json.dumps(items) and str(place) not in json.dumps(items)
    assert all(not x["pinned"] and not x["archived"] for x in items)
    inference = find(place, "comparison")
    assert inference["ref"]["comparisonId"] == saved["id"]
    organize(place, training, "pin")
    assert api.project_experiments(place)[0]["pinned"]
    organize(place, inference, "archive")
    assert find(place, "comparison")["archived"]
    assert not api.inference_comparison(place, saved["id"])["stale"]
    assert api.traces(place) == before and (place / "history.jsonl").read_bytes() == runs
    api.remove_trace(place, ref["id"], 2)
    assert find(place, "comparison")["status"] == "stale"
    assert not any(row["kind"] == "plan" for row in api.project_experiments(place))


def test_plan_edits_keep_pin_without_reusing_it_for_the_next_experiment(place):
    api.example_traces(place)
    ref = api.diagnosis_groups(place, "1.7", example=True)[0]["cases"][0]
    trace = api.plan_trace_change(place, **ref, kind="tools", note="try one")
    initial = find(place, "plan")
    organize(place, initial, "pin")
    pinned = find(place, "plan")
    assert pinned["pinned"]
    edited = api.plan_trace_change(place, trace["id"], trace["revision"], "workflow", "try two")
    current = find(place, "plan")
    assert current["id"] == initial["id"] and current["pinned"]
    with pytest.raises(Problem, match="changed"):
        organize(place, pinned, "archive")
    organize(place, current, "archive")
    archived = find(place, "plan")
    assert archived["archived"] and not archived["pinned"]
    with pytest.raises(Problem, match="available"):
        organize(place, archived, "pin")
    organize(place, archived, "restore")
    assert not find(place, "plan")["archived"]
    organize(place, find(place, "plan"), "archive")
    cleared = api.plan_trace_change(place, trace["id"], edited["revision"], "", "")
    assert api.project_experiments(place) == []
    api.plan_trace_change(place, trace["id"], cleared["revision"], "tools", "new")
    assert find(place, "plan")["id"] != initial["id"] and not find(place, "plan")["archived"]


def test_concurrent_and_cross_project_actions(place):
    other = place / "other"
    other.mkdir()
    for folder in (place, other):
        run_record(folder)
    original = find(place, "run")
    with pytest.raises(Problem, match="changed"):
        organize(other, original, "pin")
    with pytest.raises(Problem, match="pin"):
        organize(place, original, "delete")

    def apply(action):
        try:
            organize(place, original, action)
        except Problem as e:
            assert "changed" in str(e)
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sum(workers.map(apply, ("pin", "archive"))) == 1
    fresh = find(place, "run")
    organize(place, fresh, "unpin" if fresh["pinned"] else "restore")
    assert find(place, "run")["stamp"] != original["stamp"]
    assert find(other, "run")["pinned"] is False


@pytest.mark.parametrize(("state", "status"), [
    ("ready", "planned"), ("running", "running"), ("waiting", "running"), ("finished", "review"),
    ("failed", "attention"), ("stopped", "attention"), ("stalled", "attention"), ("unknown", "attention"),
])
def test_run_state_mapping_is_read_only(place, state, status):
    name = run_record(place, state)
    assert find(place, "run")["status"] == status
    Project(place).folder(name).rmdir()
    assert find(place, "run")["status"] == "stale"


def test_remote_status_is_a_local_snapshot(place, monkeypatch):
    name = run_record(place, "ready")
    p = Project(place)
    with p.lock():
        p.add("sent", name, to="PRIVATE_remote")
    task = tasks.place(computers.id_of(p, name))
    task.mkdir(parents=True)
    write_json(task / "status.json", dict(state="running", about=dict(steps=["train"])))
    monkeypatch.setattr(computers, "going", lambda *a: pytest.fail("Resumed a worker"))
    assert find(place, "run")["status"] == "running"
    assert "PRIVATE_" not in str(api.project_experiments(place))


def test_registry_respects_project_database_boundary(tmp_path):
    other = tmp_path / "outside"
    other.mkdir()
    try:
        (tmp_path / "eval").symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks not available")
    with pytest.raises(Problem, match="own Eval folder"):
        api.project_experiments(tmp_path)
    assert not list(other.iterdir())


def test_workspace_preferences(place):
    for workspace in ("agent", "training", "inference"):
        assert api.set_client_preferences(dict(workspace=workspace, startPage="experiments"))["workspace"] == workspace
    with pytest.raises(Problem, match="supported"):
        api.set_client_preferences(dict(workspace="other"))
