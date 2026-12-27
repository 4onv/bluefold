"""Read saved paired experiments and protect decisions against stale or substituted evidence."""

import json

import pytest

from bluefold import agents, api, platforms, traces
from bluefold.engine import Problem

from .test_traces import STREAM, label, ref

CURRENT = "PRIVATE_CONTROL"
CANDIDATE = "PRIVATE_CANDIDATE"


def add(project, name, version, actual):
    t = api.import_trace(project, STREAM, name, version)
    return label(project, t, prompt="PRIVATE_INPUT_" + name, expected="PRIVATE_GOLD_" + name, actual=actual)


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("Unexpected agent discovery"))

    def ask(agent, message, schema, **kw):
        data = json.loads(message.split("\n\n")[-1])
        failed = {CURRENT: "A", CANDIDATE: "B"}[data["instruction"]]
        answers = []
        for item in reversed(data["inputs"]):
            name = item["task"][-1]
            answers.append(dict(row=item["row"], response=("PRIVATE_MISS_" if name == failed else "PRIVATE_GOLD_") + name))
        return {"answer": {"answers": answers}}

    monkeypatch.setattr(agents, "ask", ask)
    source = add(tmp_path, "A", "base", "PRIVATE_ORIGINAL_A")
    add(tmp_path, "B", "base", "PRIVATE_ORIGINAL_B")
    add(tmp_path, "C", "base", "PRIVATE_GOLD_C")
    return api.plan_trace_change(tmp_path, **ref(source), kind="prompt", note=CANDIDATE, threshold=60)


def run(project, source, version="trial", scope="suite"):
    args = dict(project=project, **ref(source), current=CURRENT, scope=scope)
    packet = api.experiment_preview(**args)
    saved = api.run_experiment(**args, version=version, stamp=packet["stamp"], preview=packet["message"],
                               agent="test", model="small", effort="high")
    return api.experiment_result(project, saved["experimentId"])


def trace(project, version, name="A"):
    return next(t for t in api.traces(project) if t["name"] == name and t["version"] == version)


def score(project, source, version):
    return api.agent_scorecard(project, source["version"], version, plan_id=source["id"])


def decide(project, source, version):
    t = trace(project, version)
    return api.record_iteration(project, **ref(source), candidate_id=t["id"], candidate_revision=t["revision"],
                                decision="keep", note="Checked the cases.", stamp=score(project, source, version)["stamp"])


def test_old_project_or_unknown_experiment_does_not_write_a_database(tmp_path):
    assert api.prompt_experiments(tmp_path, "missing") == []
    with pytest.raises(Problem) as exc:
        api.experiment_result(tmp_path, "missing")
    assert exc.value.code == "not_found" and not (tmp_path / "eval").exists()
    with traces.store(tmp_path, writing=True) as db:
        db.execute("DROP TABLE experiments")
    assert api.prompt_experiments(tmp_path, "missing") == []
    with traces.store(tmp_path) as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='experiments'").fetchone()


def test_comparison_is_control_vs_candidate_and_verification_uses_original(tmp_path, plan):
    result = run(tmp_path, plan)
    assert result["source"] == plan["id"] and result["canVerify"]
    assert (result["baseline"], result["current"], result["instruction"]) == ("base", CURRENT, CANDIDATE)
    assert (result["controlPass"], result["candidatePass"], result["fixed"], result["regressed"]) == (2, 2, 1, 1)
    assert [(r["name"], r["change"]) for r in result["rows"]] == [("A", "fixed"), ("B", "regressed"), ("C", "same")]
    for row in result["rows"]:
        assert row["input"] == "PRIVATE_INPUT_" + row["name"]
        assert row["expected"] == "PRIVATE_GOLD_" + row["name"]
        for arm in ("control", "candidate"):
            saved = api.trace(tmp_path, row[arm]["id"])
            assert saved["experimentArm"] == arm and saved["experimentId"] == result["id"]
            assert row[arm]["answer"] == saved["actual"] and row[arm]["outcome"] == saved["outcome"]
    report = score(tmp_path, plan, "trial")
    assert report["fixed"] == 1 and report["regressed"] == 0 and report["goal"]["status"] == "met"
    assert "PRIVATE_" not in json.dumps([report, api.traces(tmp_path)])
    entry = decide(tmp_path, plan, "trial")
    assert entry["suite"]["before"]["pass"] == 1 and entry["suite"]["after"]["pass"] == 2
    assert entry["candidate"]["id"] == result["rows"][0]["candidate"]["id"]
    assert entry["proposal"] == CANDIDATE and entry["candidate"]["promptTrial"]
    assert "PRIVATE_" not in json.dumps({k: v for k, v in entry.items() if k != "proposal"})
    assert api.iterations(tmp_path) == [entry]
    assert api.experiment_result(tmp_path, result["id"]) == dict(result, canVerify=False)


def test_history_lists_only_summary_fields_for_this_source_newest_first(tmp_path, plan):
    first = run(tmp_path, plan)
    second = run(tmp_path, plan, "next", "case")
    assert len(second["rows"]) == 1 and second["rows"][0]["name"] == "A"
    history = api.prompt_experiments(tmp_path, plan["id"])
    assert history == [{k: t[k] for k in ("id", "createdAt", "agent", "model", "effort", "scope", "version")}
                       for t in (second, first)]
    assert "PRIVATE_" not in json.dumps(history) and first["effort"] == "high"
    assert not api.prompt_experiments(tmp_path, trace(tmp_path, "base", "B")["id"])
    assert api.experiment_result(tmp_path, first["id"]) == first
    assert score(tmp_path, plan, "next")["goal"]["reason"] == "coverage"
    with pytest.raises(Problem) as exc:
        api.experiment_result(tmp_path / "another", first["id"])
    assert exc.value.code == "not_found"


def test_an_experiment_from_before_the_effort_was_kept_still_opens(tmp_path, plan):
    result = run(tmp_path, plan)
    with traces.store(tmp_path, writing=True) as db:
        db.execute("UPDATE experiments SET record=json_remove(record,'$.effort')")
    assert api.experiment_result(tmp_path, result["id"]) == dict(result, effort=None)
    assert api.prompt_experiments(tmp_path, plan["id"])[0]["effort"] is None


def test_control_never_qualifies_as_a_candidate_or_meets_the_goal(tmp_path, plan):
    control = run(tmp_path, plan)["control"]
    report = score(tmp_path, plan, control)
    assert report["after"]["pass"] == 2
    assert report["goal"]["status"] == "incomplete" and report["goal"]["reason"] == "stale"
    with pytest.raises(Problem, match="control"):
        decide(tmp_path, plan, control)
    assert not api.iterations(tmp_path) and api.trace(tmp_path, plan["id"]) == plan


@pytest.mark.parametrize("case", ["A", "B"])
def test_new_source_or_sibling_revision_preserves_history_but_blocks_verification(tmp_path, plan, case):
    result = run(tmp_path, plan)
    revised = api.plan_trace_change(tmp_path, **ref(trace(tmp_path, "base", case)), kind="prompt", note="Other instruction", threshold=60)
    source = revised if case == "A" else plan
    assert api.experiment_result(tmp_path, result["id"]) == dict(result, canVerify=False)
    assert score(tmp_path, source, "trial")["goal"]["reason"] == "stale"
    with pytest.raises(Problem):
        decide(tmp_path, source, "trial")
    assert not api.iterations(tmp_path) and api.trace(tmp_path, plan["id"]) == source


@pytest.mark.parametrize("arm", ["control", "candidate"])
@pytest.mark.parametrize("change", ["edit", "delete_and_reuse", "revise"])
def test_changed_or_replaced_sibling_answer_invalidates_experiment_and_decision(tmp_path, plan, arm, change):
    result = run(tmp_path, plan)
    version = result["control"] if arm == "control" else result["version"]
    sibling = trace(tmp_path, version, "C")
    if change == "delete_and_reuse":
        api.remove_trace(tmp_path, **ref(sibling))
        replacement = add(tmp_path, "C", version, "PRIVATE_GOLD_C")
        assert sibling["id"] != replacement["id"]
    elif change == "edit":
        label(tmp_path, sibling, prompt="PRIVATE_INPUT_C", expected="PRIVATE_GOLD_C", actual="PRIVATE_NEW")
    else:
        api.plan_trace_change(tmp_path, **ref(sibling), kind="tools", note="Other plan")
    with pytest.raises(Problem) as exc:
        api.experiment_result(tmp_path, result["id"])
    assert exc.value.code == "not_ready"
    assert score(tmp_path, plan, "trial")["goal"]["reason"] == "stale"
    with pytest.raises(Problem):
        decide(tmp_path, plan, "trial")
    assert not api.iterations(tmp_path) and api.trace(tmp_path, plan["id"]) == plan


def test_additional_candidate_cases_cannot_fill_gaps_in_an_approved_experiment(tmp_path, plan):
    result = run(tmp_path, plan, scope="case")
    add(tmp_path, "B", result["version"], "PRIVATE_GOLD_B")
    add(tmp_path, "C", result["version"], "PRIVATE_GOLD_C")
    assert api.experiment_result(tmp_path, result["id"]) == dict(result, canVerify=False)
    assert score(tmp_path, plan, result["version"])["goal"]["reason"] == "stale"
    with pytest.raises(Problem, match="candidate suite"):
        decide(tmp_path, plan, result["version"])
    assert not api.iterations(tmp_path)


def test_substituting_an_untagged_focal_case_cannot_authorize_a_mixed_suite(tmp_path, plan):
    result = run(tmp_path, plan)
    version = result["version"]
    api.remove_trace(tmp_path, **ref(trace(tmp_path, version)))
    add(tmp_path, "A", version, "PRIVATE_GOLD_A")
    assert score(tmp_path, plan, version)["goal"]["reason"] == "stale"
    with pytest.raises(Problem):
        decide(tmp_path, plan, version)
    assert not api.iterations(tmp_path) and api.trace(tmp_path, plan["id"]) == plan


def test_decision_without_suite_threshold_still_checks_the_control(tmp_path, plan):
    source = api.plan_trace_change(tmp_path, **ref(plan), kind="prompt", note=CANDIDATE)
    result = run(tmp_path, source)
    candidate = trace(tmp_path, "trial")
    api.remove_trace(tmp_path, **ref(trace(tmp_path, result["control"], "B")))
    with pytest.raises(Problem) as exc:
        api.record_iteration(tmp_path, **ref(source), candidate_id=candidate["id"],
                             candidate_revision=candidate["revision"], decision="keep", note="One case only.")
    assert exc.value.code == "not_ready"
    assert not api.iterations(tmp_path) and api.trace(tmp_path, source["id"]) == source


def test_deleting_source_removes_its_manifests_even_if_name_and_version_are_reused(tmp_path, plan):
    first = run(tmp_path, plan)
    second = run(tmp_path, plan, "next")
    api.remove_trace(tmp_path, **ref(plan))
    assert not api.prompt_experiments(tmp_path, plan["id"])
    new = add(tmp_path, "A", "base", "PRIVATE_ORIGINAL_A")
    assert not api.prompt_experiments(tmp_path, new["id"])
    for result in (first, second):
        with pytest.raises(Problem) as exc:
            api.experiment_result(tmp_path, result["id"])
        assert exc.value.code == "not_found"
