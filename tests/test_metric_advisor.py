"""Verify the exact numeric evidence sent to a selected agent, with offline responders."""

import json

import pytest

from bluefold import (
    agents,
    api,
    diagnosis,
    inference_live,
    metric_advisor,
    metric_loop,
    platforms,
)
from bluefold.engine import Problem

START = 1_761_234_567_890
SECRET = "PRIVATE_PROJECT_OR_PROMPT"
ADVICE = dict(observation="The queue grew.", hypothesis="The arrival rate rose.", alternative="Prefill slowed.",
              experiment="Reduce concurrency on identical requests.", verification="Compare P95 and task accuracy.",
              evidence=[1])


def relation():
    return dict(primary="waiting", secondary="ttftP95Ms", at=START + 3, correlation=.79324,
                points=[[START + i, i, 100 + 5 * i] for i in range(8)], primaryLabel=SECRET,
                secondaryLabel=SECRET, code=SECRET, title=SECRET, experiment=SECRET, raw=SECRET)


def body(packet):
    return json.loads(packet["message"].split("\n\n")[-1])


def test_shared_ordinals_strip_timestamps_private_fields_and_unsupported_metrics():
    pair = relation()
    spike = dict(primary="temperatureC", points=[[START + 3, 90, None], [START + 6, 45, None]], at=START + 3)
    request = metric_advisor.packet("inference", [pair, spike, dict(pair, primary=SECRET)])
    assert set(request) == {"message", "stamp"}
    assert SECRET not in str(request) and str(START)[:10] not in str(request)
    first, second = body(request)["findings"]
    assert first["count"] == 8 and first["r"] == .7932
    assert first["focus"] == second["focus"] == 4
    assert [4, 3, 115] in first["samples"] and second["samples"] == [[4, 90], [7, 45]]
    assert first["metrics"][1]["unit"] == "ms"
    pair["points"][1][2] += 1
    changed = metric_advisor.packet("inference", [pair, spike])
    assert changed["message"] == request["message"] and changed["stamp"] != request["stamp"]


def test_only_supported_finite_metrics_enter_a_preview():
    for domain, findings in [
        ("unknown", [relation()]), ("inference", []), ("training", [relation()]),
        ("inference", [dict(relation(), primary=SECRET)]),
        ("inference", [dict(relation(), points=[[START + 3, float("inf"), 1]])]),
        ("inference", [dict(relation(), points=[[START + 3, False, 1]])]),
        ("inference", [dict(relation(), points=[[START + 3, 1, SECRET]])]),
        ("inference", [dict(relation(), points=[[START + 3, 1, 1]] * 121)]),
    ]:
        assert metric_advisor.packet(domain, findings) is None


@pytest.fixture
def approved(monkeypatch):
    packet = metric_advisor.packet("inference", [relation()])
    source = dict(session=SECRET, stamp=packet["stamp"])
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(metric_loop, "current_packet", lambda ref: packet if ref == source else None)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unexpected agent request"))
    return dict(source=source, stamp=packet["stamp"], preview=packet["message"], approved=True,
                agent="chosen", effort="low", model="small")


def test_send_requires_fresh_approval_for_the_exact_source_and_message(place, approved):
    for change in [dict(approved=1), dict(approved=False), dict(source=None), dict(source={"session": "changed"}),
                   dict(stamp="old"), dict(preview="changed"), dict(model="--flag")]:
        with pytest.raises(Problem):
            api.review_metric_diagnosis(**(approved | change))


def test_expiration_after_sending_allows_scoped_reply_but_blocks_resubmission(place, approved, monkeypatch):
    def respond(agent, preview, schema, *, model, effort, role, use, keep_out):
        assert (agent, model, effort, role, use) == ("chosen", "small", "low", diagnosis.ROLE, "analysis")
        assert preview == approved["preview"] and SECRET not in preview
        assert schema["additionalProperties"] is False and set(schema["required"]) == set(ADVICE)
        assert place / "home" in keep_out
        monkeypatch.setattr(metric_loop, "current_packet", lambda source: None)
        return dict(answer=ADVICE)

    monkeypatch.setattr(agents, "ask", respond)
    assert api.review_metric_diagnosis(**approved) == ADVICE
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(**approved)
    assert caught.value.code == "not_ready"


@pytest.mark.parametrize("citation", [1, 2])
def test_running_log_keeps_evidence_and_citations_frozen_during_agent_call(place, monkeypatch, citation):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    folder = place / SECRET
    folder.mkdir()
    log = folder / "metrics.jsonl"
    log.write_text("".join(json.dumps(dict(step=i, loss=2.4 - i * .3, eval_loss=v)) + "\n"
                           for i, v in enumerate([2.3, 1.45, 1.07, 1.12, 1.26])))
    report = api.training_log(str(folder))
    packet = report["workflow"]["analysis"]["packet"]
    assert len(body(packet)["findings"]) == 1
    source = dict(path=str(folder), run=report["focus"])
    sent = []

    def respond(agent, preview, *args, **options):
        sent.append(preview)
        with log.open("a") as stream:
            stream.write('{"step":5,"loss":0.9,"eval_loss":10}\n')
        return dict(answer=dict(ADVICE, evidence=[citation]))

    monkeypatch.setattr(agents, "ask", respond)
    args = dict(source=source, stamp=packet["stamp"], preview=packet["message"], agent="local", approved=True)
    if citation == 1:
        assert api.review_metric_diagnosis(**args) == ADVICE
    else:
        with pytest.raises(Problem) as caught:
            api.review_metric_diagnosis(**args)
        assert caught.value.code == "agent_reply"
    assert len(body(metric_loop.current_packet(source))["findings"]) == 2
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(**args)
    assert caught.value.code == "not_ready" and sent == [packet["message"]]


@pytest.mark.parametrize("reply", [
    {}, dict(ADVICE, execute=True), dict(ADVICE, observation=" "), dict(ADVICE, experiment="who\0"),
    dict(ADVICE, alternative="x" * 901), dict(ADVICE, verification=1),
    *(dict(ADVICE, evidence=r) for r in [1, [], [True], [0], [2], [1, 1], ["1"], [1, 2, 3, 4]]),
])
def test_invalid_agent_advice_and_bad_references_are_rejected(place, approved, monkeypatch, reply):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: dict(answer=reply))
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(**approved)
    assert caught.value.code == "agent_reply"


@pytest.mark.skipif(platforms.WINDOWS, reason="Local command agents require WSL on Windows")
def test_training_log_uses_an_approved_numeric_snapshot_and_keeps_rows_private(place, planner):
    folder = place / SECRET
    folder.mkdir()
    log = folder / "metrics.jsonl"
    log.write_text("".join(json.dumps(dict(step=i, loss=2 - i / 10, eval_loss=v, prompt=SECRET)) + "\n"
                           for i, v in enumerate([2, 1, 1.2, 1.4])))
    report = api.training_log(str(folder))
    request = report["workflow"]["analysis"]["packet"]
    source = dict(path=str(folder), run=report["focus"])
    args = dict(source=source, stamp=request["stamp"], preview=request["message"], agent="planner", approved=True)
    assert planner.prompts() == []
    assert [2, 1, 1.9] in body(request)["findings"][0]["samples"]
    planner.plan(ADVICE)
    assert api.review_metric_diagnosis(**args) == ADVICE
    prompt, = planner.prompts()
    assert args["preview"] in prompt and SECRET not in prompt and str(folder) not in prompt
    log.write_text(log.read_text() + '{"step":4,"loss":1.1,"eval_loss":1.6}\n')
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(**args)
    assert caught.value.code == "not_ready" and len(planner.prompts()) == 1


def test_live_review_keeps_the_approved_window_as_new_readings_arrive(place, monkeypatch):
    monkeypatch.setattr(inference_live, "_sessions", {})
    monkeypatch.setattr(platforms, "WINDOWS", False)
    target = dict(localPort=8000)
    scope = api.inference_live_preview(target)
    monitor = api.start_inference_live(target, scope["stamp"], approved=True)["id"]
    sent = []

    def sample(session):
        step = len(session.history)
        metrics = dict(waiting=step, ttftP95Ms=20 + step * 10)
        return dict(at=START + 2000 * step, engine=dict(metrics=metrics, name=SECRET), host=None)

    def respond(agent, preview, *args, **options):
        sent.append(preview)
        return dict(answer=ADVICE)

    monkeypatch.setattr(inference_live, "_sample", sample)
    monkeypatch.setattr(agents, "ask", respond)
    for _ in range(7):
        packet = api.inference_live_sample(monitor)["analysis"]["packet"]
    assert not sent and packet
    latest = api.inference_live_sample(monitor)["analysis"]["packet"]
    assert latest["stamp"] != packet["stamp"] and latest["message"] != packet["message"]
    source = dict(session=monitor, stamp=packet["stamp"])
    args = dict(source=source, stamp=packet["stamp"], preview=packet["message"], agent="local", approved=True)
    assert api.review_metric_diagnosis(**args) == ADVICE
    assert sent == [packet["message"]]
    assert all(private not in sent[0] for private in (SECRET, str(START), monitor))
    api.stop_inference_live(monitor)
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(**args)
    assert caught.value.code == "not_ready" and len(sent) == 1
