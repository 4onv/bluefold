import pytest

from bluefold import agents, api, traces, workflow_runner
from bluefold.engine import Problem


def sample(project):
    api.example_traces(project)
    return next(t for t in api.traces(project) if t["name"] == "RF-018" and t["version"] == "1.7")


@pytest.mark.parametrize("rule", ["retry", "unknown"])
def test_offline_exercise(tmp_path, monkeypatch, rule):
    def forbidden(*args, **kwargs):
        pytest.fail("No program or provider should run")

    monkeypatch.setattr(agents, "ask", forbidden)
    monkeypatch.setattr(workflow_runner, "configured", forbidden)
    t = sample(tmp_path)
    job = api.try_refund_fix(tmp_path, t["id"], t["revision"], rule)
    assert job == dict(version="Sample fix 1", attempts=3, scored=24)
    stats = api.workflow_stability(tmp_path, job["version"])
    assert stats["unstable"] == (2 if rule == "retry" else 0)
    assert stats["passAllK"] == (.75 if rule == "retry" else 1)
    assert stats["metrics"]["p95Ms"] is stats["metrics"]["tokensPerPass"] is None
    report = api.decision_report(tmp_path, "1.7", job["version"], plan_id=t["id"])
    assert report["status"] == ("blocked" if rule == "retry" else "incomplete")
    assert "RF-018" not in report["markdown"]
    plan = api.trace(tmp_path, t["id"])
    with pytest.raises(Problem, match="existing plan"):
        api.try_refund_fix(tmp_path, t["id"], plan["revision"], rule)
    first = next(r for r in api.traces(tmp_path) if r["name"] == "RF-018" and r["version"] == job["version"])
    card = api.agent_scorecard(tmp_path, "1.7", job["version"], plan_id=t["id"])
    assert card["goal"]["status"] == "met" and not card["regressed"]
    assert card["evidence"]["status"] == report["status"]
    assert card["evidence"]["reasons"] == report["reasons"]
    assert card["evidence"]["repeats"] == dict(selected=1, attempts=3, total=24, passed=22 if rule == "retry" else 24)
    saved = api.record_iteration(tmp_path, t["id"], plan["revision"], first["id"], first["revision"],
                                 "revise", "Check real runs.", stamp=card["stamp"])
    assert saved["suite"]["evidence"] == api.iterations(tmp_path)[0]["suite"]["evidence"] == card["evidence"]
    plan = api.trace(tmp_path, t["id"])
    assert api.try_refund_fix(tmp_path, t["id"], plan["revision"], rule)["version"] == "Sample fix 2"


@pytest.mark.parametrize("change", ["real", "invalid", "stale", "broken"])
def test_unrelated_projects_and_incomplete_tasks_are_untouched(tmp_path, change):
    t = sample(tmp_path)
    if change in ("real", "broken"):
        with traces.store(tmp_path, writing=True) as db:
            row = traces.regression(db, "1.7")["RF-013"]
            row["example" if change == "real" else "prompt"] = False if change == "real" else "missing lookup"
            traces.persist(db, row)
    before = api.traces(tmp_path)
    with pytest.raises(Problem):
        api.try_refund_fix(tmp_path, t["id"], t["revision"] + int(change == "stale"), "" if change == "invalid" else "unknown")
    assert api.traces(tmp_path) == before
