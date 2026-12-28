"""A local study can inspire a plan. Only its opaque link follows the plan into history."""

import json
from collections import OrderedDict
from pathlib import Path

import pytest

from bluefold import agents, api, paper_sources, papers, platforms
from bluefold.engine import Problem

from .test_iterations import pair, plan, save
from .test_studies import FIRST, SECOND, paper, reply, unexpected
from .test_traces import STREAM, label, ref


@pytest.fixture
def report_id(monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(paper_sources, "search", lambda _: [paper(FIRST), paper(SECOND)])
    selected = api.research_sources("public", "public")
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply(selected)})
    report = api.research_brief("PRIVATE_QUESTION", [s["ref"] for s in selected], "codex")
    monkeypatch.setattr(agents, "ask", unexpected)
    monkeypatch.setattr(paper_sources, "search", unexpected)
    return report["id"]


def test_link_follows_the_plan_to_a_verified_decision_only(place, report_id):
    source, candidate = pair(place)
    active = plan(place, source, report_id=report_id, metric="correctness", threshold=100)
    assert api.trace(place, source["id"])["changeReportId"] == report_id
    assert "PRIVATE_QUESTION" not in json.dumps(active)
    summary = next(t for t in api.traces(place) if t["id"] == source["id"])
    assert api.research_experiments(place, report_id)["plans"] == [dict(summary, changeMetric="correctness", changeThreshold=100)]
    assert api.research_experiments(place / "other", report_id) == dict(plans=[], decisions=[]) and not (place / "other").exists()
    assert api.research_experiments(place, "a" * 32) == dict(plans=[], decisions=[])

    card = api.agent_scorecard(place, "v1", "v2", plan_id=source["id"])
    exported = api.decision_report(place, "v1", "v2", plan_id=source["id"], stamp=card["stamp"])
    for row in [api.traces(place), card, exported, api.regression_suite(place, "v1"),
                api.trace_message(place, source["id"]), api.diagnosis_preview(place, "Review these failures")]:
        assert report_id not in json.dumps(row) and "PRIVATE_QUESTION" not in json.dumps(row)

    entry = api.record_iteration(place, **ref(active), candidate_id=candidate["id"], candidate_revision=candidate["revision"],
                                 decision="keep", note="No regressions", stamp=card["stamp"])
    assert entry["reportId"] == report_id and entry["suite"]["fixed"] == 1
    assert "PRIVATE_QUESTION" not in json.dumps(entry)
    assert api.research_experiments(place, report_id) == dict(plans=[], decisions=[dict(entry, linkedRegressions=[])])
    assert api.research_experiments(place, "f" * 32)["decisions"] == []
    assert api.trace(place, source["id"]) == dict(source, revision=active["revision"] + 1)
    api.remove_research_report(report_id)
    assert api.iterations(place) == [entry]
    assert report_id not in json.dumps(api.traces(place, include_decisions=True))


def test_deleting_a_report_preserves_existing_links_but_prevents_new_ones(place, report_id):
    source, candidate = pair(place)
    active = plan(place, source, report_id=report_id)
    api.remove_research_report(report_id)
    with pytest.raises(Problem, match="no longer exists"):
        plan(place, candidate, report_id=report_id)
    edited = api.plan_trace_change(place, **ref(active), kind="prompt", note="Check the receipt.")
    assert edited["changeReportId"] == report_id
    assert report_id not in json.dumps(api.prompt_preview(place, **ref(edited)))
    updated = plan(place, edited, report_id=report_id, metric="tokens")
    row, = api.research_experiments(place, report_id)["plans"]
    assert row["changeMetric"] == "tokens" and "changeThreshold" not in row
    assert "changeNote" not in row and "changeReportId" not in row
    detached = plan(place, updated, report_id="")
    assert "changeReportId" not in detached and not api.research_experiments(place, report_id)["plans"]
    assert "reportId" not in save(place, detached, candidate)


def test_invalid_or_damaged_link_cannot_replace_a_plan(place, report_id):
    source, _ = pair(place)
    active = plan(place, source)
    for invalid in (False, [], 0, 42, "bad", " " + report_id):
        with pytest.raises(Problem):
            plan(place, active, report_id=invalid)
        with pytest.raises(Problem):
            api.research_experiments(place, invalid)
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_reports SET report='{}' WHERE id=?", (report_id,))
    with pytest.raises(Problem, match="no longer matches"):
        plan(place, active, report_id=report_id)
    assert api.trace(place, source["id"]) == active


def test_removal_clears_the_link_and_training_never_includes_it(place, report_id):
    source = label(place, api.import_trace(place, STREAM, "Refund", "v1"), use="train")
    active = plan(place, source, report_id=report_id)
    exported = api.trace_training_data(place, "dpo", [ref(active)])
    assert report_id not in Path(exported["path"]).read_text()
    with pytest.raises(Problem, match="Clear"):
        api.plan_trace_change(place, **ref(active), kind="", note="", report_id=report_id)
    cleared = api.plan_trace_change(place, **ref(active), kind="", note="")
    assert "changeReportId" not in cleared and "changeReportId" not in plan(place, cleared)
    assert not api.research_experiments(place, report_id)["plans"]


def test_replacing_a_removed_change_with_a_harness_plan_starts_unlinked(place, report_id):
    api.example_traces(place)
    case = next(t for t in api.traces(place) if t["name"] == "RF-018" and t["version"] == "1.7")
    active = plan(place, case, report_id=report_id)
    with pytest.raises(Problem, match="existing plan"):
        api.harness_optimization_options(place, **ref(active), finding="retry")
    cleared = api.plan_trace_change(place, **ref(active), kind="", note="", report_id="")
    args = dict(project=place, **ref(cleared), finding="retry", metric="correctness", threshold=100,
                patch=dict(schema=1, op="limit_retries", value=1))
    preview = api.harness_optimization_preview(**args)
    harness = api.save_harness_optimization(**args, stamp=preview["stamp"])
    assert "changeReportId" not in harness and not api.research_experiments(place, report_id)["plans"]
    with pytest.raises(Problem, match="harness"):
        plan(place, harness, report_id=report_id)
