"""Check what is sent in one paid call and what survives in the local evidence library."""

import json
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pytest

from bluefold import agents, api, blogs, paper_reader, paper_sources, papers, platforms
from bluefold import research_answers as qa
from bluefold.engine import Problem
from bluefold.engine.files import digest, home
from bluefold.research_search import search_research

from .test_research_questions import passage
from .test_studies import FIRST, REVISION, SECOND, TOPIC, paper, unexpected


@pytest.fixture(autouse=True)
def offline(place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(qa, "_pending", {})
    monkeypatch.setattr(paper_reader, "fetch_text", unexpected)
    monkeypatch.setattr(paper_reader, "fetch_pdf", unexpected)
    monkeypatch.setattr(blogs, "_get", unexpected)
    monkeypatch.setattr(paper_sources, "_read", unexpected)


@pytest.fixture
def selection():
    api.save_papers([papers._preview(paper(key))["ref"] for key in (FIRST, SECOND)])
    hits = search_research("latency")["hits"]
    refs = {hit["excerpt"]["sourceId"]: hit["ref"] for hit in hits}
    return dict(topic=TOPIC, agent="codex", refs=[refs[FIRST], refs[SECOND]])


def reply(preview, kind="agreement"):
    evidence = [dict(id=p["id"], quote=p["text"]) for p in preview["passages"]]
    return dict(findings=[dict(kind=kind, claim="Both reports link retries to latency.", evidence=evidence)],
                limitations=["The tasks differ."])


def test_review_selection_only_and_keep_independent_snapshot(selection, planner, monkeypatch):
    assert qa.research_answers() == []
    saved = {row["id"]: row for row in api.paper_library()}
    api.update_paper(FIRST, saved[FIRST]["revision"], "PRIVATE notes", False)
    papers.keep(papers.pdf(SECOND), b"PRIVATE file")
    quote = "The authors report no change to mean latency."
    pdf = passage(saved[SECOND], mode="pdf", quote=quote, page=7, offset=49, context="PRIVATE context")
    question = api.save_research_question("PRIVATE idea", excerpt=pdf)
    qid, clip = question["id"], question["excerpts"][0]["id"]
    api.add_research_excerpt(qid, dict(pdf, page=4, quote="PRIVATE unrelated result"))
    args = dict(selection, agent="planner", refs=selection["refs"][:1], question_id=qid, excerpt_ids=[clip])
    preview = qa.research_answer_preview(**args)
    assert not planner.prompts()
    assert [row["saved"] for row in preview["passages"]] == [False, True]
    assert preview["passages"][1]["excerpt"] == dict(pdf, context="")
    planner.plan(reply(preview, "conflict"))
    token = preview["confirmation"]
    result = qa.research_answer(**args, confirmation=token)
    prompt, = planner.prompts()
    public = json.loads(next(s for s in prompt.splitlines() if s.startswith('{"topic"')))
    assert public == dict(topic=TOPIC, passages=[dict(id="P1", title=paper(FIRST)["title"], text=paper(FIRST)["abstract"]),
                                                 dict(id="P2", title=pdf["title"], text=quote)])
    for secret in ("PRIVATE", qid, clip, FIRST, SECOND, token, *selection["refs"]):
        assert secret not in prompt
    assert token not in json.dumps(result) and "PRIVATE" not in json.dumps(result)
    assert qa.research_answers(qid) == [{k: result[k] for k in ("id", "createdAt", "topic", "agent", "questionId")}]
    assert qa.research_answers("f" * 32) == []
    monkeypatch.setattr(agents, "ask", unexpected)
    with pytest.raises(Problem, match="Review"):
        qa.research_answer(**args, confirmation=token)
    # Deleting questions and sources should not destroy a saved answer, or require its agent.
    for row in api.paper_library():
        api.remove_paper(row["id"], row["revision"])
    api.remove_research_question(qid)
    (home() / "agents.json").unlink()
    assert qa.research_answer_detail(result["id"]) == result
    qa.remove_research_answer(result["id"])
    assert not qa.research_answers()
    for fn in (qa.remove_research_answer, qa.research_answer_detail):
        with pytest.raises(Problem, match="no longer"):
            fn(result["id"])


def test_confirmation_covers_source_agent_and_question(selection, monkeypatch):
    monkeypatch.setattr(agents, "ask", unexpected)
    for token in [None, "", True, {}, "invented"]:
        with pytest.raises(Problem):
            qa.research_answer(**selection, confirmation=token)
    for patch in [dict(topic="A different question"), dict(agent="claude"), dict(model="another"),
                  dict(effort="high"), dict(refs=selection["refs"][::-1])]:
        preview = qa.research_answer_preview(**selection)
        with pytest.raises(Problem, match="request changed"):
            qa.research_answer(**dict(selection, **patch), confirmation=preview["confirmation"])
    token = qa.research_answer_preview(**selection)["confirmation"]
    api.remove_paper(FIRST, next(s for s in api.paper_library() if s["id"] == FIRST)["revision"])
    with pytest.raises(Problem, match="changed or was removed"):
        qa.research_answer(**selection, confirmation=token)
    assert not qa.research_answers()


def test_confirmation_does_not_transfer_to_a_different_login(selection, monkeypatch):
    monkeypatch.setattr(agents, "ask", unexpected)
    preview = qa.research_answer_preview(**selection)
    accounts = api.add_agent_account("codex", "Second")
    api.switch_agent_account("codex", accounts["accounts"][-1]["id"])
    with pytest.raises(Problem, match="request changed"):
        qa.research_answer(**selection, confirmation=preview["confirmation"])


def test_confirm_once_even_with_two_windows(selection, monkeypatch):
    def ask(*args, **kwargs):
        calls.append(args)
        assert kwargs["use"] == "research" and home() in kwargs["keep_out"]
        assert kwargs["model"] == "selected" and kwargs["effort"] == "high"
        return dict(answer=reply(preview))

    def send(_):
        try:
            return qa.research_answer(**selection, confirmation=preview["confirmation"])
        except Problem as exc:
            assert exc.code == "not_ready"
            return None

    calls = []
    selection.update(model="selected", effort="high")
    monkeypatch.setattr(agents, "ask", ask)
    preview = qa.research_answer_preview(**selection)
    assert not calls
    with ThreadPoolExecutor(2) as pool:
        records = list(pool.map(send, range(2)))
    assert len(calls) == sum(bool(r) for r in records) == len(qa.research_answers()) == 1


def test_reject_unsafe_inputs_without_agent_calls(selection, monkeypatch):
    monkeypatch.setattr(agents, "ask", unexpected)
    one, two = selection["refs"]
    for patch in [dict(refs=[one]), dict(refs=[one, one]), dict(refs=[one] * 9), dict(refs=[one, {"text": "guess"}]),
                  dict(refs=one), dict(refs=[one, "0" * 64]), dict(topic=" "), dict(topic="x" * 501), dict(agent="fixed"),
                  dict(agent=None), dict(effort="larger"), dict(model="--flag"), dict(excerpt_ids=["0" * 32]),
                  dict(excerpt_ids=[False]), dict(question_id="0" * 32), dict(refs=[two], excerpt_ids={"id": "1"})]:
        with pytest.raises(Problem):
            qa.research_answer_preview(**dict(selection, **patch))
    key = api.save_research_question(TOPIC, excerpt=passage(papers._preview(paper(REVISION))))
    clip = key["excerpts"][0]["id"]
    args = dict(selection, refs=[one], question_id=key["id"], excerpt_ids=[clip])
    with pytest.raises(Problem, match="revisions"):
        qa.research_answer_preview(**args)
    args["refs"] = [two]
    token = qa.research_answer_preview(**args)["confirmation"]
    api.remove_research_excerpt(key["id"], clip)
    with pytest.raises(Problem, match="no longer"):
        qa.research_answer(**args, confirmation=token)
    assert not qa.research_answers()


def test_invalid_or_uncited_comparisons_are_never_saved(selection, monkeypatch):
    preview = qa.research_answer_preview(**selection)
    valid = reply(preview)
    claim = valid["findings"][0]
    item, other = claim["evidence"]
    for bad in [dict(valid, findings=[]), dict(valid, limitations=[]), dict(valid, extra=True)] + [
        dict(valid, findings=[dict(claim, **patch)]) for patch in [
            dict(kind="fact"), dict(claim="[P99] invented link"), dict(evidence=[]),
            dict(evidence=[item]), dict(evidence=[item, item]), dict(evidence=[item, dict(other, id="P3")]),
            dict(evidence=[item, dict(other, quote=item["quote"])]), dict(evidence=[item, dict(other, quote="too short")]),
            dict(kind="finding", evidence=[item]), dict(evidence=[item, dict(other, url="https://example.org/")]),
        ]
    ]:
        monkeypatch.setattr(agents, "ask", lambda *a, bad=bad, **kw: dict(answer=bad))
        token = qa.research_answer_preview(**selection)["confirmation"]
        with pytest.raises(Problem) as error:
            qa.research_answer(**selection, confirmation=token)
        assert error.value.code == "agent_reply"
    assert not qa.research_answers()


def test_check_each_comparison_and_saved_quotes(selection, monkeypatch):
    question = api.save_research_question(TOPIC, excerpt=passage(papers._preview(paper(REVISION))))
    selection.update(question_id=question["id"], excerpt_ids=[question["excerpts"][0]["id"]])
    preview = qa.research_answer_preview(**selection)
    result = reply(preview)
    claim = result["findings"][0]
    first, second, revision = claim["evidence"]
    # The total number of sources is sufficient, but this apparent agreement
    # cites two revisions of just one paper.
    result["findings"] = [dict(claim, evidence=[first, revision]), dict(claim, kind="finding", evidence=[second])]
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: dict(answer=result))
    with pytest.raises(Problem, match="Each agreement"):
        qa.research_answer(**selection, confirmation=preview["confirmation"])
    result["findings"][0]["evidence"] = [first, second]
    token = qa.research_answer_preview(**selection)["confirmation"]
    saved = qa.research_answer(**selection, confirmation=token)
    assert qa.research_answer_detail(saved["id"]) == saved
    saved["findings"][0]["evidence"][0]["quote"] = "Unsupported conclusion."
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_answers SET snapshot=?,checksum=?", (json.dumps(saved), digest(saved)))
    with pytest.raises(Problem, match="no longer matches"):
        qa.research_answer_detail(saved["id"])


def test_expired_and_reconfigured_agent_require_new_review(selection, planner, monkeypatch):
    monkeypatch.setattr(agents, "ask", unexpected)
    args = dict(selection, agent="planner")
    token = qa.research_answer_preview(**args)["confirmation"]
    qa._pending[token] = (0, qa._pending[token][1])
    with pytest.raises(Problem, match="Review"):
        qa.research_answer(**args, confirmation=token)
    token = qa.research_answer_preview(**args)["confirmation"]
    file = home() / "agents.json"
    changed = json.loads(file.read_text())
    changed["planner"]["command"].append("other-provider")
    file.write_text(json.dumps(changed))
    with pytest.raises(Problem, match="request changed"):
        qa.research_answer(**args, confirmation=token)
    assert not planner.prompts()


def test_selected_excerpts_alone_without_originals(selection, monkeypatch):
    first = api.save_research_question("PRIVATE question", excerpt=passage(paper(FIRST)))
    q = api.add_research_excerpt(first["id"], passage(paper(SECOND)))
    for row in api.paper_library():
        api.remove_paper(row["id"], row["revision"])
    args = dict(topic=TOPIC, agent="codex", question_id=q["id"], excerpt_ids=[p["id"] for p in q["excerpts"]])
    preview = qa.research_answer_preview(**args)
    assert all(row["saved"] for row in preview["passages"])
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: dict(answer=reply(preview)))
    record = qa.research_answer(**args, confirmation=preview["confirmation"])
    assert record["questionId"] == q["id"]
    qa.remove_research_answer(record["id"])
    assert api.research_question(q["id"]) == q
