"""The assistant may propose searches and a comparison, but cannot supply its own sources."""

import json
import sys
from copy import deepcopy

import pytest

from bluefold import agents, paper_agent, platforms, projects, research_agent
from bluefold.engine import Problem

TOPIC = "Can we cut the cost of repeated tasks without losing correct answers?"
STEPS = [
    dict(question="Which interventions cut costs?", query="agent token efficiency"),
    dict(question="Which tasks regress?", query="multi-agent reliability"),
]
PAPER = dict(
    id="2602.12345v2", kind="paper", title="Reusing shared history", published="2026-02-11",
    text="We studied a synthetic benchmark. Shorter histories used fewer tokens.",
    source="arXiv", ref="PRIVATE", notes="PRIVATE", url="https://arxiv.org/abs/2602.12345v2",
)
POST = dict(
    id="post:" + "a" * 32, kind="post", title="History truncation", published="2026-03-20",
    text="Follow-up tasks sometimes required earlier context. We used three repetitions.",
    source="Lab", ref="PRIVATE", body="PRIVATE", url="https://example.org/post",
)
SOURCES = [PAPER, POST]
REPORT = {
    "findings": [
        dict(claim="The authors report lower token use.", evidence=[dict(id=PAPER["id"], quote="Shorter histories used fewer tokens.")]),
        dict(claim="Some tasks still required history.", evidence=[dict(id=POST["id"], quote="Follow-up tasks sometimes required earlier context.")]),
    ],
    "limitations": ["The paper uses synthetic tasks and the post covers few trials."],
    "followUp": "context truncation regression",
    "experiment": dict(kind="context", metric="tokens", note="Compare full and shortened histories on the same tasks.",
                       target="Use fewer tokens per pass and retain all prior passes.", sourceId=PAPER["id"]),
}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(agents, "every", agents.own)


@pytest.mark.skipif(sys.platform == "win32", reason="The stand-in is an executable Python script")
def test_real_adapter_with_a_stand_in(planner):
    planner.plan({"steps": STEPS}, REPORT)
    assert research_agent.plan(TOPIC, "planner") == STEPS
    assert research_agent.synthesize(TOPIC, SOURCES, "planner") == REPORT
    planning, synthesis = planner.prompts()
    assert PAPER["text"] not in planning
    assert PAPER["text"] in synthesis and POST["text"] in synthesis
    for message in (planning, synthesis):
        assert TOPIC in message and paper_agent.ROLE in message
        assert "PRIVATE" not in message


def test_only_allowlisted_source_fields_reach_the_chosen_agent(monkeypatch, tmp_path):
    project = tmp_path / "secret-project"
    projects.remember(project)

    def ask(agent, prompt, schema, *, model, keep_out, effort, role, use):
        assert (agent, model, effort, role, use) == ("codex", "small", "low", paper_agent.ROLE, "research")
        assert str(project) in keep_out and tmp_path / "home" in keep_out
        assert "PRIVATE" not in prompt and str(project) not in prompt
        data = json.loads(prompt.split("\n\n")[-1])
        if schema == research_agent.PLAN_SCHEMA:
            assert data == {"topic": TOPIC}
            return {"answer": {"steps": [dict(STEPS[0], query="  agent   token efficiency "), STEPS[1]]}}
        assert schema == research_agent.REPORT_SCHEMA
        fields = ("id", "kind", "title", "published", "text")
        assert data == {"topic": TOPIC, "sources": [{k: item[k] for k in fields} for item in SOURCES]}
        return {"answer": REPORT}

    monkeypatch.setattr(agents, "ask", ask)
    assert research_agent.plan(TOPIC, "codex", "small", "low") == STEPS
    assert research_agent.synthesize(TOPIC, SOURCES, "codex", "small", "low") == REPORT


@pytest.mark.parametrize("query", [
    "", "123 456", "agent OR tokens", "agent andnot reliability", "site:example.org", "a@b.com", "--help",
    "one two three four five six seven eight nine", "agent-eval " + "x" * 100, "agent\nprivate", 2, [],
])
def test_no_search_syntax_in_plans_or_follow_ups(query):
    with pytest.raises(Problem):
        research_agent.validate_plan([STEPS[0], dict(STEPS[1], query=query)])
    if query != "":
        with pytest.raises(Problem):
            research_agent.validate_report(dict(REPORT, followUp=query), SOURCES)


@pytest.mark.parametrize("steps", [
    None, [], STEPS[:1], STEPS * 3, [STEPS[0], None], [STEPS[0], dict(STEPS[1], extra=True)],
    [STEPS[0], dict(STEPS[1], query="EFFICIENCY token agent")], [STEPS[0], dict(STEPS[1], question="x" * 301)],
])
def test_bad_plan(monkeypatch, steps):
    monkeypatch.setattr(agents, "ask", lambda *args, **kwargs: {"answer": {"steps": steps}})
    with pytest.raises(Problem) as exc:
        research_agent.plan(TOPIC, "codex")
    assert exc.value.code == "agent_reply"


def test_no_invalid_request_reaches_a_provider(monkeypatch):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unexpected provider call"))
    for args in [("", "codex"), ("x" * 501, "codex"), (TOPIC, "fixed"), (TOPIC, "codex", "--model")]:
        with pytest.raises(Problem):
            research_agent.plan(*args)
    for bad in (None, {}, [POST], SOURCES * 5, [PAPER, PAPER], [PAPER, dict(PAPER, id="2602.12345v1")],
                [PAPER, None], [PAPER, dict(POST, kind="page")], [PAPER, dict(POST, id="post:invalid")],
                [PAPER, dict(POST, text="x" * 321)], [POST, dict(PAPER, text="x" * 8001)],
                [POST, dict(PAPER, id=PAPER["url"])], [POST, dict(PAPER, title="")],
                [POST, dict(PAPER, published="2026-05-33")]):
        with pytest.raises(Problem):
            research_agent.synthesize(TOPIC, bad, "claude")
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem):
        research_agent.synthesize(TOPIC, SOURCES, "codex")


@pytest.mark.parametrize("patch", [
    {"other": True}, {"findings": None}, {"findings": [None]}, {"findings": REPORT["findings"] * 4},
    {"findings": REPORT["findings"][:1]}, {"limitations": []}, {"limitations": [None]},
    {"limitations": ["\x00"]}, {"limitations": ["x" * 501]}, {"limitations": ["https://example.org"]},
    {"limitations": ["gap"] * 6}, {"followUp": None}, {"experiment": None},
])
def test_malformed_or_single_source_report(monkeypatch, patch):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": dict(REPORT, **patch)})
    with pytest.raises(Problem) as exc:
        research_agent.synthesize(TOPIC, SOURCES, "claude")
    assert exc.value.code == "agent_reply"


@pytest.mark.parametrize("patch", [
    {"claim": " "}, {"claim": "x" * 601}, {"claim": "Source [1]"}, {"claim": "See https://example.org"},
    {"evidence": []}, {"evidence": [None]}, {"other": "no"}, {"evidence": REPORT["findings"][0]["evidence"] * 2},
])
def test_invalid_findings(patch):
    report = deepcopy(REPORT)
    report["findings"][0].update(patch)
    with pytest.raises(Problem):
        research_agent.validate_report(report, SOURCES)


@pytest.mark.parametrize("patch", [
    {"id": "2602.12345v1"}, {"id": {}}, {"url": "https://example.org"}, {"quote": "Shorter"},
    {"quote": "Shorter histories used fewer tokens!"}, {"quote": POST["text"]}, {"quote": PAPER["title"]},
    {"quote": "x" * 351}, {"quote": []},
])
def test_citations_must_be_exact_and_from_the_named_source(patch):
    report = deepcopy(REPORT)
    report["findings"][0]["evidence"][0].update(patch)
    with pytest.raises(Problem):
        research_agent.validate_report(report, SOURCES)


@pytest.mark.parametrize("patch", [
    {"metric": "quality"}, {"kind": "unrecognized"}, {"sourceId": "2601.01000"}, {"sourceId": []},
    {"target": ""}, {"note": "x" * 2001}, {"target": "x" * 501}, {"note": "[see](file:///local)"},
    {"run": True},
])
def test_experiment_is_bounded_and_uses_a_cited_source(patch):
    # A selected but uncited paper cannot be attached as evidence for an experiment.
    sources = [*SOURCES, dict(PAPER, id="2601.01000")]
    report = dict(REPORT, experiment=dict(REPORT["experiment"], **patch))
    with pytest.raises(Problem):
        research_agent.validate_report(report, sources)


def test_cross_source_claim_with_no_follow_up_rechecks_against_the_current_passages(monkeypatch):
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Local recheck must be offline"))
    passages = [item["evidence"][0] for item in REPORT["findings"]]
    report = dict(REPORT, findings=[dict(claim="Lower usage may come at a cost.", evidence=passages)], followUp="")
    assert research_agent.validate_report(report, SOURCES) == report
    with pytest.raises(Problem, match="quote"):
        research_agent.validate_report(report, [PAPER, dict(POST, text="A revised summary with different results.")])


def test_abstention_never_invents_an_experiment(monkeypatch):
    response = dict(findings=[], limitations=["Unrelated abstracts."], followUp="agent reliability", experiment=None)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": response})
    with pytest.raises(Problem, match="Insufficient evidence") as exc:
        research_agent.synthesize(TOPIC, SOURCES, "claude")
    assert exc.value.code == "agent_reply"
    assert "Unrelated abstracts." in exc.value.detail
    assert "agent reliability" in exc.value.detail
