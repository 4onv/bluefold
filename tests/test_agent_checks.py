"""Check an actual temporary Python agent before and after a reviewed edit."""

import json
import time
from pathlib import Path

import pytest

from bluefold import agent_callable, agents, api, platforms, projects, workflow_runner
from bluefold.engine import Problem

pytestmark = pytest.mark.skipif(platforms.WINDOWS, reason="Python agent checks require WSL 2 on Windows")

SOURCE = """# PRIVATE_SOURCE
def answer(task):
    print("PRIVATE_LOG")
    return {"response": "settled", "costUsd": 0.02, "toolCalls": 2, "toolErrors": 1}
"""
CASES = [
    dict(prompt="Missing receipt", expected="unknown"),
    dict(prompt="Receipt timed out", expected="unknown"),
    dict(prompt="Confirmed receipt", expected="settled"),
]


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(projects, "place", lambda: tmp_path / "projects")
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unexpected provider call"))
    source = tmp_path.resolve() / "source"
    source.mkdir()
    (source / "agent.py").write_text(SOURCE)
    return str(source)


def preview(root, **options):
    return api.agent_check_preview(root, "agent.py", "answer", "v1", cases=CASES, **options)


def verify(root, project, **options):
    return api.agent_check_preview(root, "agent.py", "answer", "v2", project=project, baseline="v1", **options)


def imported(**overrides):
    project = projects.make("Evaluation")["folder"]
    rows = [dict(case, id=f"T{i}", response="settled") for i, case in enumerate(CASES)]
    rows[0].update(overrides)
    if overrides.get("simulated"):
        for row in rows:
            row["simulated"] = True
    api.import_agent_run(project, "v1", rows)
    return project


@pytest.mark.parametrize("replacement, regressed", [
    ('"unknown"', 1),
    ('"settled" if task.startswith("Confirmed") else "unknown"', 0),
])
def test_review_apply_compare_and_undo(root, tmp_path, monkeypatch, replacement, regressed):
    calls = []
    execute = workflow_runner._execute

    def observe(command, payload, folder, check):
        task = CASES[len(calls) % len(CASES)]["prompt"]
        assert json.loads(payload) == [root, "agent.py", "answer", task]
        assert all(case["expected"] not in repr(command[1:]) for case in CASES)
        calls.append(task)
        return execute(command, payload, folder, check)

    monkeypatch.setattr(workflow_runner, "_execute", observe)
    assert api.agent_check_options(root, "agent.py") == dict(functions=["answer"], versions=[])
    first = preview(root)
    assert not calls and not projects.known()
    original = api.run_agent_check(first["id"], approved=True)
    project = original["project"]
    assert all(r["toolCalls"] == 2 and r["toolErrors"] == 1 for r in api.traces(project))
    assert [c["passed"] for c in original["checks"]] == [False, False, True]
    assert api.agent_check_options(root, "agent.py", project)["versions"] == ["v1"]

    file = Path(root) / "agent.py"
    packet = api.code_preview(root, ["agent.py"], "Require confirmation before reporting payment.")
    edit = dict(path=file.name, old='"settled"', new=replacement)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: dict(answer=dict(summary="Check receipt.", edits=[edit])))
    draft = api.draft_code(packet["id"], "codex", approved=True)
    assert file.read_text() == SOURCE
    undo = api.apply_code(draft["id"], approved=True)["undo"]
    assert file.read_text() == SOURCE.replace(edit["old"], replacement)
    second = verify(root, project)
    assert first["cases"] == second["cases"]
    assert calls == [c["prompt"] for c in CASES]
    result = api.run_agent_check(second["id"], approved=True)
    assert calls == [c["prompt"] for c in CASES] * 2
    assert [c["wasPassing"] for c in result["checks"]] == [False, False, True]
    assert all(c["before"] == "settled" and c["previousCostUsd"] == c["costUsd"] == 0.02 for c in result["checks"])
    assert all(c["durationMs"] > 0 and c["previousMs"] > 0 for c in result["checks"])
    assert sum(c["passed"] for c in result["checks"]) == 3 - regressed
    score = api.agent_scorecard(project, "v1", "v2")
    assert (score["fixed"], score["regressed"]) == (2, regressed)
    if regressed:
        assert api.decision_report(project, "v1", "v2")["status"] == "blocked"
    api.undo_code(undo, approved=True)
    assert file.read_text() == SOURCE
    assert not list(tmp_path.rglob("workflows.json"))
    saved = b"".join(p.read_bytes() for p in Path(project).rglob("*") if p.is_file())
    for private in [root, "PRIVATE_SOURCE", "PRIVATE_LOG", first["id"], second["id"], first["interpreter"]]:
        assert private.encode() not in saved


def test_explicit_one_time_approval_and_stop_before_launch(root):
    packet = preview(root)
    with pytest.raises(Problem, match="approve"):
        api.run_agent_check(packet["id"])
    with pytest.raises(Problem, match="approve"):
        api.run_agent_check(packet["id"], approved=1)
    assert not projects.known()
    assert api.stop_agent_check(packet["id"]) == dict(stopped=True)
    with pytest.raises(Problem, match="Preview"):
        api.run_agent_check(packet["id"], approved=True)
    token = preview(root)["id"]
    api.run_agent_check(token, approved=True)
    with pytest.raises(Problem, match="Preview"):
        api.run_agent_check(token, approved=True)


def test_expired_preview_cannot_run(root, monkeypatch):
    packet = preview(root)
    later = time.monotonic() + 3600
    monkeypatch.setattr(time, "monotonic", lambda: later)
    monkeypatch.setattr(agent_callable, "run", lambda *a, **kw: pytest.fail("Unexpected launch"))
    with pytest.raises(Problem, match="Preview"):
        api.run_agent_check(packet["id"], approved=True)


@pytest.mark.parametrize("cases", [CASES[:1], CASES * 5, [CASES[0], CASES[0]], [CASES[0], dict(CASES[1], expected=" ")]])
def test_expect_multiple_distinct_labelled_cases(root, cases):
    with pytest.raises(Problem):
        api.agent_check_preview(root, "agent.py", "answer", "v1", cases=cases)


def test_deleted_project_is_not_recreated_after_preview(root, monkeypatch):
    project = projects.make("Empty")["folder"]
    packet = preview(root, project=project)
    Path(project).rmdir()
    monkeypatch.setattr(agent_callable, "run", lambda *a, **kw: pytest.fail("Unexpected launch"))
    with pytest.raises(Problem, match="project"):
        api.run_agent_check(packet["id"], approved=True)
    with pytest.raises(Problem, match="project"):
        preview(root, project=project)
    assert not Path(project).exists()


def test_training_overlap_blocks_preview_and_stale_approval(root, monkeypatch):
    project = projects.make("Training")["folder"]
    packet = preview(root, project=project)
    monkeypatch.setattr(agent_callable, "run", lambda *a, **kw: pytest.fail("Unexpected launch"))
    case = CASES[-1]
    row = api.import_agent_run(project, "train", [dict(case, id="T1", response="settled")])
    api.label_trace(project, row["focus"], 1, case["prompt"], case["expected"], "settled", "train")
    with pytest.raises(Problem, match="training"):
        preview(root, project=project)
    with pytest.raises(Problem, match="training"):
        api.run_agent_check(packet["id"], approved=True)
    assert [r["version"] for r in api.traces(project)] == ["train"]


@pytest.mark.parametrize("change", ["source", "interpreter", "label", "version"])
def test_revalidate_after_preview_before_launch(root, monkeypatch, change):
    project = imported()
    monkeypatch.setattr(agent_callable, "run", lambda *a, **kw: pytest.fail("Unexpected launch"))
    with pytest.raises(Problem, match="already exists"):
        preview(root, project=project)
    with pytest.raises(Problem, match="saved cases"):
        verify(root, project, cases=CASES)
    packet = verify(root, project)
    if change == "source":
        (Path(root) / "agent.py").write_text(SOURCE + "# changed\n")
    elif change == "interpreter":
        monkeypatch.setattr(agent_callable, "interpreter_stamp", lambda root: "changed")
    elif change == "label":
        case = api.traces(project)[0]
        api.label_trace(project, case["id"], case["revision"], "Updated input", "paid", "settled", "regression")
    else:
        api.import_agent_run(project, "v2", [dict(CASES[0], id="T0", response="paid")])
    before = api.traces(project)
    with pytest.raises(Problem, match="already exists|changed"):
        api.run_agent_check(packet["id"], approved=True)
    assert api.traces(project) == before


@pytest.mark.parametrize("overrides", [
    dict(verdict="fail"), dict(simulated=True), dict(response=""), dict(capped=True),
    dict(verdict="pass", check=dict(id="payment", kind="state", fingerprint="v1"),
         state=dict(source="live", fingerprint="order")),
])
def test_exclude_entire_suite_if_not_real_exact_answer_evidence(root, overrides):
    project = imported(**overrides)
    assert not api.agent_check_options(root, "agent.py", project)["versions"]
    with pytest.raises(Problem, match="exact answer"):
        verify(root, project)


@pytest.mark.parametrize("change", ["cancel", "source", "label"])
def test_interrupted_batch_never_persists_partial_or_stale_results(root, monkeypatch, change):
    project = imported()
    packet = verify(root, project)
    run = agent_callable.run
    calls = []

    def interrupt(*args, **kwargs):
        result = run(*args, **kwargs)
        calls.append(result)
        if change == "cancel":
            assert api.stop_agent_check(packet["id"])["stopped"]
        elif change == "source":
            (Path(root) / "agent.py").write_text(SOURCE + "# changed\n")
        elif len(calls) == len(CASES):
            case = api.traces(project)[0]
            api.label_trace(project, case["id"], case["revision"], "Changed", "paid", "settled", "regression")
        return result

    monkeypatch.setattr(agent_callable, "run", interrupt)
    with pytest.raises(Problem) as exc:
        api.run_agent_check(packet["id"], approved=True)
    assert exc.value.code == ("cancelled" if change == "cancel" else "changed")
    assert len(calls) == (len(CASES) if change == "label" else 1)
    assert {row["version"] for row in api.traces(project)} == {"v1"}
    assert not api.stop_agent_check(packet["id"])["stopped"]
