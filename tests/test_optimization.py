"""Local harness plans, approvals and the boundary between history and exported evidence."""

import json

import pytest

from bluefold import agents, api, optimization, workflow_runner
from bluefold.engine import Problem

from .test_export_harness import CLAUDE_END, assistant, call, result
from .test_harness import calls, labels
from .test_trace_readers import SECRET, stream

RETRY = dict(schema=1, op="limit_retries", value=0)
PROMPT = dict(schema=1, op="append_instruction", value="Private instruction.\nKeep the receipt.")


def save(args):
    packet = api.harness_optimization_preview(**args)
    return api.save_harness_optimization(**args, stamp=packet["stamp"])


@pytest.fixture
def sample(tmp_path):
    api.example_traces(tmp_path)
    case = next(t for t in api.traces(tmp_path) if t["name"] == "RF-018" and t["version"] == "1.7")
    return dict(project=tmp_path, id=case["id"], revision=case["revision"], finding="retry",
                patch=RETRY, metric="correctness", threshold=100)


@pytest.mark.parametrize(("finding", "op", "value", "kind", "bounds"), [
    ("repeated_success", "reuse_read_only", True, "tools", None),
    ("retry", "limit_retries", 1, "workflow", [0, 3]),
    ("input_growth", "limit_history", 4, "context", [1, 32]),
    ("delegation", "limit_delegations", 0, "routing", [0, 5]),
])
def test_only_the_matching_policy_or_an_appended_instruction(tmp_path, finding, op, value, kind, bounds):
    events = stream(assistant("first", call("a"), input_tokens=10), result("a", True),
                    assistant("second", call("b"), input_tokens=1300), result("b"),
                    assistant("third", call("c"), call("d", "Agent"), input_tokens=10), result("c"), result("d"), CLAUDE_END)
    row = labels(tmp_path, api.import_trace(tmp_path, events, "lookup", "base"))
    args = dict(project=tmp_path, id=row["id"], revision=row["revision"], finding=finding)
    options = api.harness_optimization_options(**args)
    policy, prompt = options["choices"]
    assert options["metric"] == "tokens" and policy["bounds"] == bounds
    assert policy["patch"] == dict(schema=1, op=op, value=value)
    assert prompt["patch"]["op"] == "append_instruction" and prompt["patch"]["value"]
    assert policy["guard"] and prompt["guard"] and SECRET not in json.dumps(options)
    args.update(metric="tokens", threshold=12.5)
    assert api.harness_optimization_preview(**args, patch=prompt["patch"])["kind"] == "prompt"
    wrong = RETRY if finding != "retry" else dict(schema=1, op="limit_history", value=1)
    with pytest.raises(Problem):
        api.harness_optimization_preview(**args, patch=wrong)
    if bounds:
        low, high = bounds
        for n in (low - 1, high + 1, True, float(low), str(high)):
            with pytest.raises(Problem):
                api.harness_optimization_preview(**args, patch=dict(policy["patch"], value=n))
        for n in bounds:
            packet = api.harness_optimization_preview(**args, patch=dict(policy["patch"], value=n))
            assert packet["patch"]["value"] == n
    saved = save(dict(args, patch=policy["patch"]))
    assert saved["changeKind"] == kind and saved["changeThreshold"] == 12.5
    with pytest.raises(Problem):
        api.harness_optimization_options(tmp_path, row["id"], saved["revision"], "retry" if finding != "retry" else "input_growth")


@pytest.mark.parametrize("patch", [
    None, [], {"op": "limit_retries", "value": 1}, dict(RETRY, schema=True), dict(RETRY, schema=1.0),
    dict(RETRY, schema=2), dict(RETRY, op=[]), dict(RETRY, op="run"), dict(RETRY, extra="private"),
    dict(RETRY, op="reuse_read_only", value=1), dict(RETRY, op="reuse_read_only", value=False),
    dict(PROMPT, value="  "), dict(PROMPT, value="one\x00two"), dict(PROMPT, value="x" * 1001),
])
def test_patch_has_a_strict_shape(patch):
    with pytest.raises(Problem):
        optimization.validate_patch(patch)


def test_requires_actionable_evidence_and_an_unclaimed_regression_case(tmp_path):
    source = api.import_trace(tmp_path, calls(True, False), "task", "base")
    with pytest.raises(Problem):
        api.harness_optimization_options(tmp_path, source["id"], source["revision"], "retry")
    row = labels(tmp_path, source)
    for finding in ("repeated_success", "unordered", None, []):
        with pytest.raises(Problem):
            api.harness_optimization_options(tmp_path, row["id"], row["revision"], finding)
    manual = api.plan_trace_change(tmp_path, row["id"], row["revision"], "workflow", "Keep this plan.")
    with pytest.raises(Problem):
        api.harness_optimization_options(tmp_path, row["id"], manual["revision"], "retry")
    assert api.trace(tmp_path, row["id"])["changeNote"] == "Keep this plan."


def test_preview_warns_about_known_recoveries_and_never_runs_a_workflow(sample, tmp_path, monkeypatch):
    monkeypatch.setattr(workflow_runner, "configured", lambda *_: pytest.fail("Planning must stay local"))
    preview = api.harness_optimization_preview(**sample)
    assert preview["steps"] == [2, 3] and preview["count"] == 8
    assert preview["successfulRetries"] == 1
    recovered, = preview["recoveryCases"]
    assert recovered["name"] == "RF-016"
    assert "changeHarness" not in api.trace(tmp_path, sample["id"])
    for metric, goal in (("reliability", 50), ("", 10), ("tokens", None), ("latency", True), ("cost", -1), ("tokens", 101)):
        with pytest.raises(Problem):
            api.harness_optimization_preview(**dict(sample, metric=metric, threshold=goal))
    for edit in ({"patch": PROMPT}, {"patch": dict(RETRY, value=1)}, {"metric": "tokens"}, {"threshold": 99}):
        with pytest.raises(Problem, match="changed"):
            api.save_harness_optimization(**dict(sample, **edit), stamp=preview["stamp"])
    # A sibling revision invalidates approval even when the recovery counts remain identical.
    sibling = api.trace(tmp_path, recovered["id"])
    api.plan_trace_change(tmp_path, sibling["id"], sibling["revision"], "other", "Check the receipt.")
    with pytest.raises(Problem, match="changed"):
        api.save_harness_optimization(**sample, stamp=preview["stamp"])
    assert api.trace(tmp_path, sample["id"])["revision"] == sample["revision"]
    assert save(sample)["changeNote"] == preview["instruction"]


def test_warning_counts_only_known_recoveries_and_bounds_the_links(tmp_path):
    no_result = stream(assistant("one", call("a")), result("a", True), assistant("two", call("b")), CLAUDE_END)
    source = labels(tmp_path, api.import_trace(tmp_path, no_result, "Unresolved", "base"))
    labels(tmp_path, api.import_trace(tmp_path, calls(True, True), "Failed again", "base"))
    for i in range(6):
        labels(tmp_path, api.import_trace(tmp_path, calls(True, False), f"Recovered {i}", "base"))
    preview = api.harness_optimization_preview(tmp_path, source["id"], source["revision"], "retry", RETRY, "tokens", 5)
    assert preview["count"] == 8 and preview["successfulRetries"] == 6
    assert len(preview["recoveryCases"]) == 5
    assert all(case["name"].startswith("Recovered") for case in preview["recoveryCases"])


def test_editing_and_clearing_preserves_the_case_until_explicit_removal(sample, tmp_path):
    saved = save(sample)
    with pytest.raises(Problem, match="changed"):
        save(sample)
    edited = save(dict(sample, revision=saved["revision"], patch=dict(RETRY, value=2)))
    assert edited["changeHarness"]["patch"]["value"] == 2 and edited["changeNote"] != saved["changeNote"]
    key = tmp_path, edited["id"], edited["revision"]
    with pytest.raises(Problem, match="harness"):
        api.plan_trace_change(*key, "other", "Overwrite")
    fields = {k: edited[k] for k in ("prompt", "expected", "actual", "use")}
    for k in fields:
        with pytest.raises(Problem, match="harness"):
            api.label_trace(*key, **{**fields, k: "none" if k == "use" else "replaced"})
    cleared = api.plan_trace_change(*key, "", "")
    assert not any(k.startswith("change") for k in cleared)
    assert api.label_trace(tmp_path, edited["id"], cleared["revision"], **dict(fields, actual="unknown"))["outcome"] == "pass"


def test_private_prompt_is_retained_in_history_only_and_regressions_block_the_goal(sample, tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Must not call an agent"))
    saved = save(dict(sample, patch=PROMPT, threshold=70))
    key = tmp_path, saved["id"], saved["revision"]
    assert saved["changeKind"] == "prompt" and saved["changeNote"].endswith(PROMPT["value"])
    for preview in (api.prompt_preview, api.experiment_preview):
        with pytest.raises(Problem, match="harness"):
            preview(*key)
    with pytest.raises(Problem, match="harness"):
        api.run_prompt_trial(*key, "simulation", "stamp", "message", "agent")
    with pytest.raises(Problem, match="harness"):
        api.run_experiment(*key, "current", "suite", "simulation", "stamp", "message", "agent")
    card = api.agent_scorecard(tmp_path, "1.7", "1.8", plan_id=saved["id"])
    assert card["goal"]["value"] == 87.5 and card["goal"]["reason"] == "regression"
    assert card["evidence"]["status"] == "blocked"
    report = api.decision_report(tmp_path, "1.7", "1.8", plan_id=saved["id"], stamp=card["stamp"])
    for public in (card, report, api.traces(tmp_path), api.monitor_insights(tmp_path), api.trace_message(tmp_path, saved["id"]),
                   api.diagnosis_preview(tmp_path, "Review the runs"), api.regression_suite(tmp_path, "1.7")):
        text = json.dumps(public)
        assert "Private instruction" not in text and "append_instruction" not in text and "changeHarness" not in text
    candidate = next(r["after"] for r in card["rows"] if r["name"] == saved["name"])
    decision = (*key, candidate["id"], candidate["revision"], "revise", "Investigate the regression.")
    with pytest.raises(Problem, match="stamp"):
        api.record_iteration(*decision)
    entry = api.record_iteration(*decision, stamp=card["stamp"])
    assert entry["suite"]["goal"] == card["goal"]
    assert api.iterations(tmp_path)[0]["harness"] == dict(finding="retry", patch=PROMPT)
    assert "changeHarness" not in api.trace(tmp_path, saved["id"])
