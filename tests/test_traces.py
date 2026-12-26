"""Exercise Eval through the same JSON calls as the window, offline and in temporary projects."""

import json
import os
from pathlib import Path

import pytest

from bluefold import api, trace_review
from bluefold.engine import Problem, data

STREAM = """{"type":"thread.started","thread_id":"PRIVATE_SESSION"}
{"type":"turn.started"}
{"type":"item.started","item":{"type":"command_execution","id":"PRIVATE_ID","command":"PRIVATE_COMMAND"}}
{"type":"item.completed","item":{"type":"command_execution","id":"PRIVATE_ID","exit_code":1,"aggregated_output":"PRIVATE_OUTPUT"}}
{"type":"item.completed","item":{"type":"agent_message","text":"PRIVATE_TEXT"}}
{"type":"turn.completed","usage":{"input_tokens":12,"output_tokens":3}}
"""


def ref(trace):
    return dict(id=trace["id"], revision=trace["revision"])


def label(project, trace, prompt="Check status", expected="pending", actual="settled", use="regression"):
    return api.label_trace(project, **ref(trace), prompt=prompt, expected=expected, actual=actual, use=use)


def test_preview_import_isolation_and_deletion(place):
    a, b = place / "first", place / "second"
    preview = api.preview_trace(STREAM)
    assert preview["status"] == "ok" and "PRIVATE_" not in json.dumps(preview)
    assert api.traces(a) == [] and not a.exists()
    trace = api.import_trace(a, STREAM, "Refund", "1.0")
    assert trace["revision"] == 1 and trace["events"] == preview["events"]
    assert trace["steps"] == 5 and trace["toolErrors"] == trace["toolCalls"] == 1
    assert trace["outcome"] == "unknown" and trace["use"] == "none"
    assert api.trace(a, trace["id"]) == trace
    assert "PRIVATE_" not in json.dumps(trace)
    assert api.traces(b) == [] and not b.exists()
    with pytest.raises(Problem) as exc:
        api.trace(b, trace["id"])
    assert exc.value.code == "not_found"
    for file in a.rglob("*"):
        if file.is_file():
            assert b"PRIVATE_" not in file.read_bytes()
            if os.name != "nt":
                assert file.stat().st_mode & 0o077 == 0
    changed = label(a, trace)
    assert changed["outcome"] == "fail" and changed["revision"] == 2
    summary, = api.traces(a)
    assert not set(summary) & {"prompt", "expected", "actual", "notes", "events", "review"}
    assert summary["outcome"] == "fail" and summary["id"] == trace["id"]
    assert api.remove_trace(a, **ref(changed))["removed"] and api.traces(a) == []
    with pytest.raises(Problem):
        api.trace(a, trace["id"])


@pytest.mark.skipif(os.name == "nt", reason="Symlinks need a separate Windows privilege")
def test_eval_directory_and_database_must_belong_to_project(place):
    other = place / "other"
    api.import_trace(other, STREAM, "case", "1.0")
    path = place / "eval"
    path.symlink_to(other / "eval", target_is_directory=True)
    with pytest.raises(Problem):
        api.traces(place)
    path.unlink()
    path.mkdir()
    (path / "traces.sqlite3").symlink_to(other / "eval" / "traces.sqlite3")
    with pytest.raises(Problem):
        api.import_trace(place, STREAM, "case", "1.0")
    assert len(api.traces(other)) == 1


@pytest.mark.parametrize("bad", [None, "1", True, 1.0, 0, 2])
def test_invalid_revision_cannot_mutate_trace(place, bad):
    original = api.import_trace(place, STREAM, "refund", "v1")
    with pytest.raises(Problem):
        label(place, dict(original, revision=bad))
    with pytest.raises(Problem):
        api.remove_trace(place, original["id"], bad)
    assert api.trace(place, original["id"]) == original


def test_stale_actions_and_review_cannot_replace_newer_labels(place, monkeypatch):
    trace = api.import_trace(place, STREAM, "refund", "v1")
    preview = api.trace_message(place, trace["id"])
    assert "PRIVATE_" not in preview and "refund" not in preview
    calls = []

    def review(*args, **kwargs):
        calls.append(1)
        label(place, trace, use="train")
        return {"finding": "Old review"}

    monkeypatch.setattr(trace_review, "review", review)
    with pytest.raises(Problem):
        api.review_trace(place, **ref(trace), agent="test", preview="different")
    assert not calls
    with pytest.raises(Problem):
        api.review_trace(place, **ref(trace), agent="test", preview=preview)
    assert len(calls) == 1
    with pytest.raises(Problem):
        api.remove_trace(place, **ref(trace))
    with pytest.raises(Problem):
        label(place, trace)
    with pytest.raises(Problem):
        api.trace_training_data(place, "sft", [ref(trace)])
    saved = api.trace(place, trace["id"])
    assert saved["review"] is None and saved["use"] == "train" and saved["revision"] == 2


def test_review_and_manual_labels_are_separate(place, monkeypatch):
    trace = label(place, api.import_trace(place, STREAM, "case", "1.0"), actual="")
    assert trace["outcome"] == "unknown" and trace["status"] == "ok"
    message = api.trace_message(place, trace["id"])
    assert all(text not in message for text in ("PRIVATE_", trace["prompt"], trace["expected"]))
    monkeypatch.setattr(trace_review, "review", lambda *a, **kw: {"evidence": [3], "finding": "Tool failed"})
    reviewed = api.review_trace(place, **ref(trace), agent="test", preview=message)
    assert reviewed["review"]["agent"] == "test" and reviewed["review"]["evidence"] == [3]
    assert reviewed["outcome"] == "unknown" and reviewed["revision"] == trace["revision"] + 1
    annotated = label(place, reviewed, actual=" pending ")
    assert annotated["review"] is None and annotated["outcome"] == "pass"
    assert label(place, annotated, expected="", use="none")["outcome"] == "unknown"


def test_change_plan_is_local_and_separate_from_evidence_and_review(place, monkeypatch):
    trace = label(place, api.import_trace(place, STREAM, "Refund", "v1"))
    message = api.trace_message(place, trace["id"])
    monkeypatch.setattr(trace_review, "review", lambda *a, **kw: {"evidence": [3], "nextCheck": "Check the fallback."})
    reviewed = api.review_trace(place, **ref(trace), agent="test", preview=message)
    note = "Handle a missing receipt.\nPRIVATE_CHANGE"
    planned = api.plan_trace_change(place, **ref(reviewed), kind="tools", note=" " + note + " ")
    assert planned == {**reviewed, "revision": reviewed["revision"] + 1, "changeKind": "tools", "changeNote": note,
                       "changeMetric": "correctness", "changeTarget": "", "changePaper": None}
    assert api.trace(place, trace["id"]) == planned
    assert api.trace_message(place, trace["id"]) == message
    summary = api.traces(place)[0]
    assert summary["changeKind"] == "tools"
    assert "PRIVATE_CHANGE" not in json.dumps(summary) and "changeNote" not in summary
    with pytest.raises(Problem):
        api.plan_trace_change(place, **ref(reviewed), kind="", note="")

    suite = api.regression_suite(place, "v1")
    assert "PRIVATE_CHANGE" not in json.dumps(suite)
    api.score_traces(place, "v1", "v2", suite["stamp"], [{"id": "Refund", "response": "pending"}])
    report = api.agent_scorecard(place, "v1", "v2")
    assert report["rows"][0]["change"] == "fixed"
    assert "PRIVATE_CHANGE" not in json.dumps(report)
    assert "changeNote" not in api.trace(place, report["rows"][0]["after"]["id"])
    edited = api.plan_trace_change(place, **ref(planned), kind="prompt", note="Ask for confirmation first.")
    relabelled = label(place, edited)
    assert relabelled["changeNote"] == "Ask for confirmation first."
    cleared = api.plan_trace_change(place, **ref(relabelled), kind="", note="")
    assert "changeKind" not in cleared and "changeNote" not in cleared
    assert all("changeKind" not in t for t in api.traces(place))


def test_change_plan_is_never_exported_or_replaced_by_invalid_input(place):
    trace = label(place, api.import_trace(place, STREAM, "Refund", "v1"), use="train")
    planned = api.plan_trace_change(place, **ref(trace), kind="workflow", note="PRIVATE_CHANGE")
    for kind, note in [("", "text"), ("unsupported", "text"), ("model", ""), ("other", " "), ("context", "a\0b"),
                       ("tools", None), ([], "text"), ("prompt", "a" * 2001)]:
        with pytest.raises(Problem):
            api.plan_trace_change(place, **ref(planned), kind=kind, note=note)
    assert api.trace(place, trace["id"]) == planned
    for method in ("sft", "dpo"):
        export = api.trace_training_data(place, method, [ref(planned)])
        assert "PRIVATE_CHANGE" not in Path(export["path"]).read_text()


@pytest.mark.parametrize("use,other", [("train", "regression"), ("regression", "train")])
def test_exclusive_by_name_and_normalized_prompt(place, use, other):
    label(place, api.import_trace(place, STREAM, "refund", "v1"), use=use)
    same = api.import_trace(place, STREAM, "refund", "v2")
    other_name = api.import_trace(place, STREAM, "another case", "v1")
    with pytest.raises(Problem):
        label(place, same, prompt="Another input", use=other)
    with pytest.raises(Problem):
        label(place, other_name, prompt=" CHECK\n  status ", use=other)
    assert label(place, other_name, prompt="Other input", use=other)["use"] == other


def test_incomplete_duplicate_or_invalid_labels_are_rejected(place):
    trace = api.import_trace(place, STREAM, "refund", "v1")
    for kwargs in (dict(use="test"), dict(expected="  "), dict(prompt=""), dict(actual="\x00"), dict(prompt="x" * 16001)):
        with pytest.raises(Problem):
            label(place, trace, **kwargs)
    label(place, trace)
    duplicate = api.import_trace(place, STREAM, "refund", "v1")
    with pytest.raises(Problem):
        label(place, duplicate, prompt="Different prompt")
    assert api.trace(place, duplicate["id"])["use"] == "none"


def test_train_files_read_as_sft_and_dpo_and_exclude_future_regression(place):
    trace = label(place, api.import_trace(place, STREAM, "refund", "v1"), use="train")
    for method in ("sft", "dpo"):
        export = api.trace_training_data(place, method, [ref(trace)])
        assert export["rows"] == 1 and export["method"] == method
        path = Path(export["path"])
        assert path.name == export["name"] and path.parent == place / "eval"
        assert "PRIVATE_" not in path.read_text()
        if os.name != "nt":
            assert path.stat().st_mode & 0o077 == 0
        row, = data.read(path, ("response",) if method == "sft" else ("chosen", "rejected"))
        assert row.question == trace["prompt"] and row.right == trace["expected"]
        assert row.rejected == (trace["actual"] if method == "dpo" else None)
    with pytest.raises(Problem):
        label(place, trace)
    api.remove_trace(place, **ref(trace))
    with pytest.raises(Problem):
        api.example_traces(place)
    other = api.import_trace(place, STREAM, "different", "v2")
    with pytest.raises(Problem):
        label(place, other, prompt="CHECK   status")


def test_training_requires_reviewed_unique_examples_and_dpo_needs_rejections(place):
    first = label(place, api.import_trace(place, STREAM, "refund", "v1"), use="train")
    second = api.import_trace(place, STREAM, "new", "v2")
    with pytest.raises(Problem):
        label(place, second, prompt="Check\t STATUS", use="train")
    for method, ids in (("other", [ref(first)]), ("sft", []), ("sft", [ref(first), ref(first)]), ("sft", [ref(first), ref(second)])):
        with pytest.raises(Problem):
            api.trace_training_data(place, method, ids)
    for actual in ("", "pending"):
        second = label(place, second, prompt="Different prompt", actual=actual, use="train")
        with pytest.raises(Problem):
            api.trace_training_data(place, "dpo", [ref(first), ref(second)])
    assert not list((place / "eval").glob("*.jsonl"))
    # A failed export must not reserve any of its inputs.
    assert label(place, first)["use"] == "regression"
    with pytest.raises(Problem):
        api.trace_training_data(place, "sft", [ref(api.trace(place, first["id"]))])


def test_example_separates_runtime_tool_and_task_and_exposes_regression(place):
    assert api.example_traces(place)["count"] == 16
    with pytest.raises(Problem):
        api.example_traces(place)
    rows = api.compare_traces(place, "1.7", "1.8")
    assert len(rows) == 8 and all(r["before"]["example"] for r in rows)
    assert [sum(r[v]["outcome"] == "pass" for r in rows) for v in ("before", "after")] == [6, 7]
    assert {r["name"]: r["change"] for r in rows if r["change"] != "same"} == {"RF-012": "regressed", "RF-014": "fixed", "RF-018": "fixed"}
    old = {r["name"]: r["before"] for r in rows}
    assert old["RF-016"]["toolErrors"] == 1 and old["RF-016"]["outcome"] == "pass"
    assert old["RF-014"]["toolErrors"] == 0 and old["RF-014"]["outcome"] == "fail"
    assert old["RF-018"]["status"] == "ok" and old["RF-018"]["toolErrors"] == 2 and old["RF-018"]["outcome"] == "fail"


def test_scoring_partial_answers_and_changed_expectations(place):
    for name in ("a", "b", "c"):
        label(place, api.import_trace(place, STREAM, name, "v1"), prompt=name)
    suite = api.regression_suite(place, "v1")
    assert suite["inputs"] == [dict(id=n, prompt=n) for n in ("a", "b", "c")]
    answers = [dict(id="a", response="pending"), dict(id="b", response="")]
    result = api.score_traces(place, "v1", "v2", suite["stamp"], answers)
    assert result == {"version": "v2", "scored": 2, "missing": 1}
    rows = api.compare_traces(place, "v1", "v2")
    assert [r["change"] for r in rows] == ["fixed", "unknown", "missing"]
    assert rows[0]["after"]["status"] == "unknown" and rows[0]["after"]["toolCalls"] == 0
    assert rows[2]["after"] is None
    with pytest.raises(Problem):
        api.score_traces(place, "v1", "v2", suite["stamp"], answers)
    label(place, rows[0]["after"], prompt="a", expected="new answer")
    assert api.compare_traces(place, "v1", "v2")[0]["change"] == "changed"


def test_bad_or_stale_batch_rolls_back_all_answers(place):
    first = label(place, api.import_trace(place, STREAM, "a", "v1"), prompt="a")
    label(place, api.import_trace(place, STREAM, "b", "v1"), prompt="b")
    stamp = api.regression_suite(place, "v1")["stamp"]
    valid = dict(id="a", response="pending")
    for bad in (valid, dict(id="absent", response="ok"), dict(id="b"), dict(id="b", response=3), None):
        with pytest.raises(Problem):
            api.score_traces(place, "v1", "v2", stamp, [valid, bad])
        assert len(api.traces(place)) == 2
    label(place, first, prompt="a", expected="updated")
    with pytest.raises(Problem):
        api.score_traces(place, "v1", "v2", stamp, [valid])
    assert len(api.traces(place)) == 2


@pytest.mark.parametrize("bad", [None, "", "   "])
def test_version_cannot_be_blank_or_mix_multiple_suites(place, bad):
    label(place, api.import_trace(place, STREAM, "a", "v1"))
    label(place, api.import_trace(place, STREAM, "a", "v2"))
    with pytest.raises(Problem):
        api.regression_suite(place, bad)
    with pytest.raises(Problem):
        api.compare_traces(place, bad, "v2")
    with pytest.raises(Problem):
        api.import_trace(place, STREAM, "a", bad)
    assert len(api.traces(place)) == 2


def test_eval_export_rejects_questions_already_reserved_for_testing(place):
    from bluefold.engine.project import Project

    p = Project(place)
    check = p.save_test([data.parse(dict(prompt="Check STATUS", response="private"))])
    p.add("test given", "run-0001", testSet=check)
    t = label(place, api.import_trace(place, STREAM, "case", "v1"), use="train")
    with pytest.raises(Problem) as caught:
        api.trace_training_data(place, "sft", [ref(t)])
    assert caught.value.code == "test_questions"
    assert not list((place / "eval").glob("*.jsonl"))
