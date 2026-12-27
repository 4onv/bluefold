"""Consent, privacy and evidence checks for analysis and text-only prompt trials."""

import json

import pytest

from bluefold import agents, api, diagnosis, platforms
from bluefold.engine import Problem

from .test_traces import STREAM, label, ref

QUESTION = "Which failures are most frequent?"
INSTRUCTION = "Require a receipt before reporting success."
SUGGESTION = dict(finding="A tool failed.", hypothesis="The fallback may be missing.",
                  kind="prompt", proposal=INSTRUCTION, metric="correctness", target="Pass this case.", evidence=[1])


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(agents, "every", lambda: pytest.fail("Agent discovery was unexpected"))
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unapproved agent request"))


def approval(packet):
    return dict(stamp=packet["stamp"], preview=packet["message"], agent="test", model="small", effort="low")


def payload(packet):
    return json.loads(packet["message"].split("\n\n")[-1])


def reply(monkeypatch, answer):
    monkeypatch.setattr(agents, "ask", lambda *args, **kwargs: {"answer": answer})


def case(place, name, version="PRIVATE_BUILD"):
    t = api.import_trace(place, STREAM, "PRIVATE_CASE_" + name, version)
    return label(place, t, prompt="Input " + name, expected="PRIVATE_GOLD_" + name, actual="PRIVATE_WRONG")


@pytest.fixture
def planned(place):
    first = case(place, "A")
    case(place, "B")
    return api.plan_trace_change(place, **ref(first), kind="prompt", note=INSTRUCTION, target="PRIVATE_TARGET")


def test_diagnosis_retains_links_locally_and_sends_only_approved_anonymous_metadata(place, planned, monkeypatch):
    other = api.open_project(str(place / "other"))
    pending = api.import_trace(place, STREAM, "PRIVATE_OPEN", "PRIVATE_OTHER")
    # A later answer-only import cannot displace a recorded execution from the limit.
    stamp = api.regression_suite(place, planned["version"])["stamp"]
    api.score_traces(place, planned["version"], "PRIVATE_ANSWERS", stamp,
                     [dict(id=planned["name"], response="PRIVATE_RESPONSE")])
    before = api.traces(place)
    packet = api.diagnosis_preview(place, QUESTION)
    assert (packet["count"], packet["passed"], packet["failed"], packet["unknown"], packet["toolErrors"]) == (3, 0, 2, 1, 3)
    row = dict(row=1, version=1, simulated=False, task="unknown", runtime="ok", toolCalls=1, toolErrors=1,
               durationMs=None, inputTokens=12, outputTokens=3, costUsd=None)
    assert payload(packet) == dict(question=QUESTION, observations=[
        row, dict(row, row=2, version=2, task="fail"), dict(row, row=3, version=2, task="fail")])
    assert not any(text in packet["message"] for text in
                   ("PRIVATE_", "Input A", "Input B", pending["id"], planned["id"], INSTRUCTION, str(place)))
    calls = []

    def ask(agent, message, schema, *, role, model, effort, keep_out, use):
        assert agent == "test" and model == "small" and effort == "low" and use == "analysis"
        assert schema == diagnosis.REVIEW_SCHEMA and role == diagnosis.ROLE
        assert all(p in keep_out for p in (place, place / "home", other["folder"]))
        calls.append(message)
        return {"answer": dict(SUGGESTION, evidence=[3, 1])}

    monkeypatch.setattr(agents, "ask", ask)
    result = api.diagnose_traces(place, QUESTION, **approval(packet))
    links = [dict(row=n, **{k: t[k] for k in ("name", "version", "revision", "id")}) for n, t in [(3, planned), (1, pending)]]
    assert calls == [packet["message"]]
    assert result == dict(SUGGESTION, evidence=links)
    assert api.traces(place) == before and api.trace(place, planned["id"]) == planned


def test_diagnosis_filters_before_limiting_and_separates_examples(place):
    with pytest.raises(Problem):
        api.diagnosis_preview(place, QUESTION)
    api.example_traces(place)
    case(place, "A", "1.7")
    case(place, "B", "1.9")
    packet = api.diagnosis_preview(place, QUESTION, limit=2, version="1.7")
    assert [(row["version"], row["simulated"]) for row in payload(packet)["observations"]] == [(1, False), (2, True)]
    assert api.diagnosis_preview(place, QUESTION, version="1.8")["passed"] == 7
    for limit in [0, -1, 101, True, 2.5, "5"]:
        with pytest.raises(Problem):
            api.diagnosis_preview(place, QUESTION, limit=limit)
    for question in [" ", "a" * 501, None]:
        with pytest.raises(Problem):
            api.diagnosis_preview(place, question)


def test_diagnosis_requires_at_most_five_even_when_more_rows_were_shown(place, monkeypatch):
    api.example_traces(place)
    packet = api.diagnosis_preview(place, QUESTION)
    assert packet["count"] == 16
    reply(monkeypatch, dict(SUGGESTION, evidence=[1, 2, 3, 4, 5, 6]))
    with pytest.raises(Problem):
        api.diagnose_traces(place, QUESTION, **approval(packet))


@pytest.mark.parametrize("answer", [
    None, {}, dict(SUGGESTION, extra="text"), dict(SUGGESTION, kind="deploy"), dict(SUGGESTION, metric="speed"),
    dict(SUGGESTION, proposal=" "), dict(SUGGESTION, proposal="x" * 1201), dict(SUGGESTION, finding=12),
    dict(SUGGESTION, target="x" * 501), dict(SUGGESTION, hypothesis="invalid\0"),
    *(dict(SUGGESTION, evidence=e) for e in ([], [1, 1], [3], [0], [True], ["1"], [1.0], [[1]], None)),
])
def test_unusable_proposal_never_creates_or_overwrites_a_plan(place, planned, monkeypatch, answer):
    packet = api.diagnosis_preview(place, QUESTION)
    reply(monkeypatch, answer)
    with pytest.raises(Problem):
        api.diagnose_traces(place, QUESTION, **approval(packet))
    assert api.trace(place, planned["id"]) == planned
    assert "changeKind" not in api.traces(place)[0]


def test_diagnosis_cannot_reuse_approval_or_cite_a_newer_revision(place, planned, monkeypatch):
    params = approval(api.diagnosis_preview(place, QUESTION)) | dict(question=QUESTION)
    for change in [dict(question="Something else"), dict(limit=1), dict(model="--flag"), dict(agent=""),
                   dict(stamp=""), dict(preview="changed")]:
        with pytest.raises(Problem):
            api.diagnose_traces(place, **(params | change))

    def ask(*args, **kwargs):
        api.plan_trace_change(place, **ref(planned), kind="routing", note="Updated plan")
        return {"answer": SUGGESTION}

    with monkeypatch.context() as m:
        m.setattr(agents, "ask", ask)
        with pytest.raises(Problem, match="changed"):
            api.diagnose_traces(place, **params)
    updated = api.diagnosis_preview(place, QUESTION)
    assert updated["message"] == params["preview"] and updated["stamp"] != params["stamp"]
    with pytest.raises(Problem, match="changed"):
        api.diagnose_traces(place, **params)


@pytest.mark.parametrize("scope", ["case", "suite"])
def test_prompt_trial_sends_only_selected_inputs_and_scores_by_row(place, planned, monkeypatch, scope):
    case(place, "C", "OTHER_VERSION")
    packet = api.prompt_preview(place, **ref(planned), scope=scope)
    names = ["A"] if scope == "case" else ["A", "B"]
    inputs = [dict(row=i, task="Input " + name) for i, name in enumerate(names, 1)]
    assert payload(packet) == dict(instruction=INSTRUCTION, inputs=inputs)
    assert packet["count"] == len(names)
    assert not any(text in packet["message"] for text in ("PRIVATE_", planned["id"], "Input C", str(place)))
    calls = []

    def ask(agent, message, schema, *, role, model, effort, keep_out, use):
        assert schema == diagnosis.TRIAL_SCHEMA and role == diagnosis.ROLE
        assert place in keep_out and agent == "test" and model == "small" and effort == "low" and use == "trial"
        calls.append(message)
        return {"answer": {"answers": [dict(row=i, response="PRIVATE_GOLD_" + name)
                                       for i, name in reversed(list(enumerate(names, 1)))]}}

    monkeypatch.setattr(agents, "ask", ask)
    result = api.run_prompt_trial(place, **ref(planned), version="trial", **approval(packet), scope=scope)
    assert result == dict(version="trial", scored=len(names), missing=2 - len(names))
    assert calls == [packet["message"]]
    saved = [t for t in api.traces(place) if t["version"] == "trial"]
    assert sorted(t["name"] for t in saved) == ["PRIVATE_CASE_" + name for name in names]
    for row in saved:
        assert row["promptTrial"] and row["answerOnly"] and row["outcome"] == "pass"
        assert row["toolCalls"] == 0 and row["durationMs"] is None and row["inputTokens"] is None
        trace = api.trace(place, row["id"])
        assert "simulation" in " ".join(trace["notes"]).lower()
        assert INSTRUCTION not in json.dumps(trace) and "PRIVATE_TARGET" not in json.dumps(trace)
    assert api.trace(place, planned["id"]) == planned
    assert api.diagnosis_preview(place, QUESTION)["count"] == 3


@pytest.mark.parametrize("bad", [
    None, {"answers": None}, {"answers": []}, {"answers": [{"row": 1, "response": "only one"}]},
    *({"answers": [{"row": 1, "response": "valid"}, invalid]} for invalid in [
        None, {}, dict(row=1, response="duplicate"), dict(row=3, response="unknown"),
        dict(row=True, response="bool"), dict(row=2, response=" "), dict(row=2, response="x" * 16001),
        dict(row=2, response="extra", verdict="pass"),
    ]),
])
def test_incomplete_or_malformed_trial_is_never_partly_saved(place, planned, monkeypatch, bad):
    packet = api.prompt_preview(place, **ref(planned), scope="suite")
    before = api.traces(place)
    reply(monkeypatch, bad)
    with pytest.raises(Problem):
        api.run_prompt_trial(place, **ref(planned), version="trial", **approval(packet), scope="suite")
    assert api.traces(place) == before


def test_trial_rechecks_consent_version_and_baseline_before_and_after_call(place, planned, monkeypatch):
    params = dict(**ref(planned), version="trial", **approval(api.prompt_preview(place, **ref(planned))))
    for change in [dict(version=planned["version"]), dict(scope="suite"), dict(scope="anything"), dict(stamp=""),
                   dict(preview="changed"), dict(revision=0), dict(model="--flag")]:
        with pytest.raises(Problem):
            api.run_prompt_trial(place, **(params | change))

    def ask(*args, **kwargs):
        case(place, "C")
        return {"answer": {"answers": [dict(row=1, response="valid")]}}

    with monkeypatch.context() as m:
        m.setattr(agents, "ask", ask)
        with pytest.raises(Problem, match="changed"):
            api.run_prompt_trial(place, **params)
    with pytest.raises(Problem, match="changed"):
        api.run_prompt_trial(place, **params)
    assert not any(t["version"] == "trial" for t in api.traces(place))


def test_trial_requires_a_regression_prompt_and_limits_the_shared_inputs(place, planned):
    other = api.traces(place)[0]
    with pytest.raises(Problem):
        api.prompt_preview(place, **ref(other))
    for i in range(11):
        case(place, str(i))
    with pytest.raises(Problem):
        api.prompt_preview(place, **ref(planned), scope="suite")
    assert api.prompt_preview(place, **ref(planned))["count"] == 1
    unlabelled = label(place, planned, use="none")
    with pytest.raises(Problem):
        api.prompt_preview(place, **ref(unlabelled))
    tools = api.plan_trace_change(place, **ref(other), kind="tools", note="Check the receipt")
    with pytest.raises(Problem):
        api.prompt_preview(place, **ref(tools))


def test_suite_cannot_mix_user_inputs_with_sample_cases(place):
    api.example_traces(place)
    sample = api.traces(place)[0]
    active = api.plan_trace_change(place, **ref(sample), kind="prompt", note=INSTRUCTION)
    case(place, "Private", sample["version"])
    with pytest.raises(Problem):
        api.prompt_preview(place, **ref(active), scope="suite")
    assert "Input Private" not in api.prompt_preview(place, **ref(active))["message"]


def test_large_suite_is_rejected_without_truncating_an_approved_case(place, planned):
    prompt = "a" * 12500
    active = label(place, planned, prompt=prompt)
    label(place, api.traces(place)[0], prompt="b" * 12500)
    with pytest.raises(Problem):
        api.prompt_preview(place, **ref(active), scope="suite")
    assert payload(api.prompt_preview(place, **ref(active)))["inputs"] == [dict(row=1, task=prompt)]


def test_windows_can_preview_but_cannot_contact_agents(place, planned, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", True)
    diagnosis_packet = api.diagnosis_preview(place, QUESTION)
    trial_packet = api.prompt_preview(place, **ref(planned))
    with pytest.raises(Problem, match="WSL"):
        api.diagnose_traces(place, QUESTION, **approval(diagnosis_packet))
    with pytest.raises(Problem, match="WSL"):
        api.run_prompt_trial(place, **ref(planned), version="trial", **approval(trial_packet))


@pytest.mark.parametrize("edit", ["answer", "plan"])
def test_trial_cannot_verify_a_later_edit(place, planned, monkeypatch, edit):
    packet = api.prompt_preview(place, **ref(planned))
    reply(monkeypatch, {"answers": [{"row": 1, "response": "correct"}]})
    api.run_prompt_trial(place, **ref(planned), version="trial", **approval(packet))
    candidate = next(t for t in api.traces(place) if t["version"] == "trial")
    if edit == "answer":
        candidate = label(place, candidate, prompt=planned["prompt"], expected=planned["expected"], actual="Edited")
        active = planned
    else:
        active = api.plan_trace_change(place, **ref(planned), kind="prompt", note="Changed")
    with pytest.raises(Problem, match="was edited" if edit == "answer" else "different plan"):
        api.record_iteration(place, **ref(active), candidate_id=candidate["id"],
                             candidate_revision=candidate["revision"], decision="keep", note="test")
    assert api.iterations(place) == []
