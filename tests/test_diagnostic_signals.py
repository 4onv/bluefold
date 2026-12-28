"""A diagnostic signal is evidence for an investigation, never a replacement grade."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from bluefold import traces
from bluefold.diagnostic_signals import classify
from bluefold.local_checks import findings
from bluefold.trace_readers import parse_trace

PRIVATE = "private-case-material"


def diagnosis(trace):
    before = deepcopy(trace)
    result = classify(trace)
    assert result == classify(trace) and before == trace
    assert PRIVATE not in json.dumps(result)
    assert set(result) == {"code", "title", "observations", "hypothesis", "nextCheck", "steps",
                           "proposal", "signals", "pattern", "patternLabel"}
    assert result["title"] and result["observations"] and result["nextCheck"]
    steps = result["steps"]
    assert steps == sorted(set(steps)) and len(steps) <= 5
    assert all(type(i) is int and 0 <= i < len(trace["events"]) for i in steps)
    assert (result["pattern"] is None) == (result["patternLabel"] is None)
    if result["pattern"]:
        assert result["pattern"] in result["signals"]
    if proposal := result["proposal"]:
        assert proposal["kind"] in traces.CHANGE_KINDS
        assert proposal["metric"] == "correctness"
        assert 0 < len(proposal["note"]) <= 2000 and 0 < len(proposal["target"]) <= 500
    return result


def test_same_evidence_on_passing_and_failing_cases(tmp_path):
    traces.examples(tmp_path)
    with traces.store(tmp_path) as db:
        cases = traces.regression(db, "1.7")
    fail, passed = diagnosis(cases["RF-018"]), diagnosis(cases["RF-013"])
    assert fail["code"] == fail["pattern"] == "reply_after_error"
    assert fail["steps"] == passed["steps"] == [2, 3, 5]
    assert "identical arguments" in " ".join(fail["observations"])
    assert "fallback" in fail["hypothesis"]
    assert fail["signals"] == passed["signals"] and fail["pattern"] in passed["signals"]
    assert passed["code"] == "passed" and passed["hypothesis"] is passed["proposal"] is None
    assert "tool_error" in passed["signals"]
    assert diagnosis(cases["RF-016"])["signals"] == ["tool_recovery", "tool_error"]
    mismatch = diagnosis(cases["RF-014"])
    assert mismatch["steps"] == [4] and mismatch["hypothesis"] is None

    # Accepting the suggestion remains a separate, explicit action.
    case = cases["RF-018"]
    assert "changeKind" not in traces.get(tmp_path, case["id"])
    saved = traces.plan_change(tmp_path, case["id"], case["revision"], **fail["proposal"])
    assert saved["changeKind"] == "workflow" and saved["outcome"] == "fail"


def test_multiple_errors_do_not_imply_an_ordered_retry(tmp_path):
    traces.examples(tmp_path)
    with traces.store(tmp_path) as db:
        case = traces.regression(db, "1.7")["RF-018"]
    for repeats in ([], [dict(previous=2, step=3, ordered=False)]):
        case["harness"]["repeats"] = repeats
        report = diagnosis(case)
        assert report["steps"] == [3, 5]
        assert "identical arguments" not in " ".join(report["observations"])


def test_state_check_outweighs_the_matching_reply_without_exposing_ids():
    baseline = Path(__file__).resolve().parents[1] / "examples/reproduce-save/baseline.jsonl"
    row = json.loads(baseline.read_text())
    stored = dict(outcome=traces.outcome(row["expected"], row["response"]),
                  answerOnly=True, events=[], **traces.stored_evidence(row))
    report = diagnosis(stored)
    assert report == diagnosis(traces.public_evidence(stored))
    assert report["code"] == "state_check" and report["steps"] == []
    assert report["observations"] == ["The reply matched the reference.", "The state check failed."]
    assert report["proposal"]["kind"] == "workflow" and "independently" in report["nextCheck"]
    assert all(value not in json.dumps(report) for record in (stored["check"], stored["state"])
               for key, value in record.items() if key in ("id", "fingerprint", "runId"))


@pytest.mark.parametrize(("source", "caveat"), [
    (None, "No state observation"), ("replay", "replayed state"), ("simulation", "simulated state")
])
def test_state_evidence_limits_are_explicit(source, caveat):
    trace = dict(answerOnly=True, outcome="pass", verdict="fail", check={"kind": "state"})
    if source:
        trace["state"] = {"source": source}
    for outcome, verdict in (("pass", "pass"), ("pass", "fail"), ("fail", "pass"), ("unknown", "unknown")):
        report = diagnosis(dict(trace, outcome=outcome, verdict=verdict))
        assert caveat in " ".join(report["observations"])
        assert report["proposal"] is report["hypothesis"] is None
        assert "fresh live state" in report["nextCheck"]


@pytest.mark.parametrize(("extra", "code"), [
    ({"outcome": "unknown"}, "unverified"),
    ({"outcome": "pass", "verdict": "unknown", "checkMissing": True}, "unverified"),
    ({"outcome": "unknown", "verdict": "pass"}, "unverified"),
    ({"outcome": "pass", "verdict": "fail"}, "external_check"),
    ({"outcome": "fail", "verdict": "fail", "checkKind": "reply"}, "external_check"),
    ({"outcome": "fail", "verdict": "pass"}, "answer_mismatch"),
    ({"outcome": "fail", "verdict": "unknown"}, "answer_mismatch"),
    ({"outcome": "fail", "capped": True}, "truncated"),
])
def test_answer_only_never_invents_execution_details(extra, code):
    trace = dict(answerOnly=True, events=[dict(kind="tool", status="error")], status="error",
                 name=PRIVATE, prompt=PRIVATE, expected=PRIVATE, actual=PRIVATE, **extra)
    report = diagnosis(trace)
    assert report["code"] == code and report["steps"] == report["signals"] == []
    if code == "unverified":
        assert report["hypothesis"] is report["proposal"] is None
    if code == "answer_mismatch":
        assert report["hypothesis"] is None and "No execution" in " ".join(report["observations"])
    if code == "truncated":
        assert "differed" not in " ".join(report["observations"])


@pytest.mark.parametrize(("kind", "status", "code"), [
    ("retrieval", "ok", "retrieval_error"), ("retrieval", "error", "runtime_error"),
    ("model", "ok", "step_error"), ("tool", "ok", "tool_failure"),
])
def test_use_structural_metadata_only(kind, status, code):
    trace = dict(status=status, events=[dict(kind=kind, status="error", label=PRIVATE)],
                 source="otlp", version=PRIVATE, review={"finding": PRIVATE}, notes=[PRIVATE])
    unknown = diagnosis(trace)
    assert unknown["code"] == "unverified" and unknown["proposal"] is unknown["hypothesis"] is None
    failed = diagnosis(dict(trace, outcome="fail"))
    assert failed["code"] == code and failed["steps"] == [0]
    assert failed["pattern"] in unknown["signals"]


def test_do_not_connect_unrelated_turns_or_treat_later_success_as_recovery():
    trace = parse_trace("""{"type":"turn.started"}
{"type":"item.completed","item":{"type":"command_execution","exit_code":2}}
{"type":"turn.completed"}
{"type":"turn.started"}
{"type":"item.completed","item":{"type":"agent_message","text":"private-case-material"}}
{"type":"turn.completed"}""")
    report = diagnosis(dict(trace, outcome="fail"))
    assert report["code"] == "tool_failure" and report["steps"] == [1]
    trace = dict(outcome="fail", status="ok", events=[
        dict(kind="tool", status="error"), dict(kind="tool", status="ok")])
    report = diagnosis(trace)
    assert report["pattern"] == "tool_recovery" and report["steps"] == [0, 1]
    assert "unconfirmed" in " ".join(report["observations"])


def test_workflow_on_synthetic_inputs_still_requires_explicit_reply_role():
    trace = dict(source="bluefold", status="ok", example=True, outcome="fail", workflowSteps=True,
                 events=[dict(kind="tool", status="error"), dict(kind="message", status="ok", label="Message")])
    assert diagnosis(trace)["code"] == "tool_failure"
    assert "reply_after_error" not in {f["code"] for f in findings(trace)}
    trace["events"][1]["label"] = "Agent reply"
    assert diagnosis(trace)["code"] == "reply_after_error"
    assert "reply_after_error" in {f["code"] for f in findings(trace)}


def test_workflow_totals_do_not_establish_tool_order_or_reply_roles():
    trace = dict(status="ok", outcome="fail", workflowId=PRIVATE, toolCalls=2, toolErrors=2,
                 events=[dict(kind="agent", status="ok", label=PRIVATE)])
    report = diagnosis(trace)
    assert report["code"] == "answer_mismatch" and report["signals"] == []
    assert "No individual workflow steps" in " ".join(report["observations"])
