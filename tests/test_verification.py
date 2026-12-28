"""Distinguish recorded grades from evidence of an agent change."""

import json

import pytest

from bluefold import api, traces, workflows
from bluefold.agent_metrics import summarize
from bluefold.engine import Problem

CHECK = dict(id="PRIVATE_save_v1", fingerprint="PRIVATE_read_back", kind="state", name="Saved")
OLD = dict(source="live", fingerprint="PRIVATE_empty", runId="PRIVATE_first")
NEW = dict(source="live", fingerprint="PRIVATE_written", runId="PRIVATE_second")
BASE = dict(id="save", prompt="Save the item", expected="saved", response="saved", verdict="fail", check=CHECK, state=OLD)
NEXT = dict(BASE, verdict="pass", state=NEW, costUsd=0.25, inputTokens=10, outputTokens=4)


def add(place, version, answer):
    return api.trace(place, api.import_agent_run(place, version, [answer])["focus"])


def plan(place, source, threshold=100):
    return api.plan_trace_change(place, source["id"], source["revision"], "workflow", "Commit before reply.", threshold=threshold)


def decide(place, source, candidate, **kwargs):
    return api.record_iteration(place, source["id"], source["revision"], candidate["id"], candidate["revision"],
                                "keep", "Read back the item.", **kwargs)


def test_matching_rule_and_different_observation_can_verify_a_change(place):
    source = plan(place, add(place, "old", BASE))
    candidate = add(place, "new", dict(NEXT, check=dict(CHECK, name="Renamed")))
    card = api.agent_scorecard(place, "old", "new", plan_id=source["id"], require_checks=True)
    row, = card["rows"]
    assert (row["change"], row["checkComparison"], row["stateComparison"]) == ("fixed", "same", "different")
    assert card["checkChanges"] == card["evidenceGaps"] == card["replayCases"] == 0
    assert card["goal"]["status"] == "met" and card["evidence"]["status"] == "review"
    assert "PRIVATE_" not in json.dumps(card)
    decide(place, source, candidate, stamp=card["stamp"], require_checks=True)


@pytest.mark.parametrize("edit", [
    dict(id="another"), dict(fingerprint="reply_only"), dict(kind="reply"),
])
def test_same_display_name_cannot_hide_a_weaker_check(place, edit):
    source = plan(place, add(place, "old", BASE), threshold=None)
    candidate = add(place, "new", dict(NEXT, check=dict(CHECK, **edit)))
    card = api.agent_scorecard(place, "old", "new", plan_id=source["id"])
    row, = card["rows"]
    assert row["gradeChange"] == "fixed" and row["change"] == "unknown"
    assert row["evidenceReason"] == "check_changed" and row["checkComparison"] == "changed"
    assert card["after"]["pass"] == 1 and card["after"]["totalTokens"] == 14
    assert card["after"]["totalCostUsd"] == 0.25
    assert card["fixed"] == card["regressed"] == card["unchanged"] == 0
    report = api.decision_report(place, "old", "new", source["id"], stamp=card["stamp"])
    assert report["status"] == "incomplete" and report["unknown"] == report["checkChanges"] == 1
    assert "external check changed" in report["markdown"] and "PRIVATE_" not in json.dumps(report)
    for options in ({}, dict(stamp=card["stamp"])):
        with pytest.raises(Problem, match="Verify both"):
            decide(place, source, candidate, **options)


@pytest.mark.parametrize(("state", "reason"), [
    (None, "state_missing"),
    (dict(NEW, source="replay"), "source_changed"),
    (dict(NEW, runId=OLD["runId"]), "state_reused"),
    (dict(OLD, runId=NEW["runId"]), "state_conflict"),
    (dict(source="live", fingerprint="another"), "run_unconfirmed"),
])
def test_incomplete_or_conflicting_state_cannot_meet_a_goal(place, state, reason):
    source = plan(place, add(place, "old", BASE))
    answer = dict(NEXT)
    if state is None:
        del answer["state"]
    else:
        answer["state"] = state
    api.score_traces(place, "old", "new", api.regression_suite(place, "old")["stamp"], [answer])
    card = api.agent_scorecard(place, "old", "new", plan_id=source["id"])
    row, = card["rows"]
    assert row["evidenceReason"] == reason and row["change"] == "unknown"
    assert card["evidenceGaps"] == 1 and card["replayCases"] == int(reason == "source_changed")
    assert card["goal"]["status"] == card["evidence"]["status"] == "incomplete"


@pytest.mark.parametrize("source", ["replay", "simulation"])
@pytest.mark.parametrize(("original", "grade"), [("pass", "regressed"), ("fail", "same")])
def test_state_divergence_in_replay_is_not_an_agent_change(source, original, grade):
    before = dict(outcome="pass", verdict=original, check=CHECK, state=dict(OLD, source=source))
    after = dict(outcome="pass", verdict="fail", check=CHECK, state=dict(NEW, source=source))
    card = summarize([dict(name="task-7", before=before, after=after, change="same")])
    row, = card["rows"]
    assert row["stateComparison"] == "different" and row["checkComparison"] == "same"
    assert row["gradeChange"] == grade and row["evidenceReason"] == source
    assert card["fixed"] == card["regressed"] == card["unchanged"] == 0
    assert card["unknown"] == card["after"]["fail"] == 1


def test_check_identity_is_required_on_both_sides_even_when_grades_exist(place):
    old, new = ({k: v for k, v in t.items() if k not in ("check", "state")} for t in (BASE, NEXT))
    add(place, "old", old)
    add(place, "new", new)
    add(place, "named", NEXT)
    for version in ("new", "named"):
        card = api.agent_scorecard(place, "old", version, require_checks=True)
        assert card["rows"][0]["evidenceReason"] == "check_unknown"
        assert card["checkGaps"] == 0 and card["evidenceGaps"] == card["unknown"] == 1
        assert card["after"]["externalChecks"] == 1 and card["evidence"]["status"] == "incomplete"


def repeat(place, source, answers):
    with traces.store(place, writing=True) as db:
        cases = traces.regression(db, "old")
        for attempt, answer in enumerate(answers, 1):
            meta = dict(workflowId="job", workflowAttempt=attempt, workflowAttempts=len(answers), workflowCases=1,
                        workflowBaseline=traces.suite_stamp(cases), trialSource=source["id"], trialRevision=source["revision"])
            workflows._save(db, cases["save"], dict(answer, durationMs=100, toolCalls=1, toolErrors=0), str(attempt), meta)
        return [traces.regression(db, str(i + 1))["save"] for i in range(len(answers))]


@pytest.mark.parametrize(("edit", "changed", "replay"), [
    (dict(verdict="fail", state=dict(NEW, runId="third")), 0, 0),
    (dict(check=dict(CHECK, fingerprint="reply"), state=dict(NEW, runId="third")), 1, 0),
    (dict(state=dict(NEW, runId="third", source="replay")), 0, 1),
    (dict(state=NEW), 0, 0),
])
def test_unselected_sibling_can_invalidate_a_positive_result(place, edit, changed, replay):
    source = plan(place, add(place, "old", BASE))
    first, _ = repeat(place, source, [NEXT, dict(NEXT, **edit)])
    card = api.agent_scorecard(place, "old", "1", plan_id=source["id"])
    assert card["rows"][0]["evidenceReason"] == "attempt_mismatch"
    assert card["fixed"] == 0 and card["unknown"] == 1 and card["goal"]["status"] == "incomplete"
    assert (card["checkChanges"], card["replayCases"]) == (changed, replay)
    assert card["efficiency"]["after"]["elapsedCount"] == 2
    with pytest.raises(Problem, match="Verify both"):
        decide(place, source, first, stamp=card["stamp"])


def test_deleted_attempt_in_a_reused_baseline_cannot_close_a_plan(place):
    source = plan(place, add(place, "old", BASE))
    first, second = repeat(place, source, [dict(BASE, state=dict(OLD, runId=run)) for run in ("a", "b")])
    new_source = plan(place, first)
    candidate = add(place, "new", NEXT)
    assert api.agent_scorecard(place, "1", "new", plan_id=first["id"])["fixed"] == 1
    traces.remove(place, second["id"], second["revision"])
    card = api.agent_scorecard(place, "1", "new", plan_id=first["id"])
    assert card["fixed"] == 0 and card["rows"][0]["evidenceReason"] == "attempt_mismatch"
    assert card["evidence"]["status"] == "incomplete"
    with pytest.raises(Problem, match="Verify both"):
        decide(place, new_source, candidate, stamp=card["stamp"])
