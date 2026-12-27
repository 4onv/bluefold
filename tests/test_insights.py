"""Read the same filtered Monitor snapshot as the desktop app, without sending any data."""

import json

import pytest

from bluefold import api, trace_review, traces
from bluefold.engine import Problem


def ref(t):
    return {"id": t["id"], "revision": t["revision"]}


def result(**fields):
    return json.dumps(dict(type="result", subtype="success", is_error=False, result="PRIVATE", **fields))


def groups(report):
    return {group["code"]: group["cases"] for group in report["findings"]}


def stored(project):
    with traces.store(project) as db:
        return list(db.execute("SELECT summary, record FROM traces ORDER BY rowid"))


def test_empty_snapshot_does_not_create_a_project(tmp_path):
    missing = tmp_path / "unopened"
    report = api.monitor_insights(missing)
    assert not missing.exists()
    assert report["count"] == 0 and report["findings"] == []
    metrics = report["metrics"]
    assert metrics["pass"] == metrics["fail"] == metrics["unverified"] == 0
    assert metrics["p95Ms"] is metrics["totalTokens"] is metrics["totalCostUsd"] is None
    api.example_traces(tmp_path)
    assert api.monitor_insights(tmp_path, []) == report


def test_refund_findings_link_to_trace_steps_without_changing_existing_records(tmp_path):
    api.example_traces(tmp_path)
    before = stored(tmp_path)
    report = api.monitor_insights(tmp_path)
    assert report["count"] == 16
    metrics = report["metrics"]
    assert (metrics["pass"], metrics["fail"], metrics["unverified"]) == (13, 3, 0)
    assert (metrics["toolCalls"], metrics["toolErrors"], metrics["unknownTools"]) == (22, 10, 0)
    assert metrics["runtimeErrors"] == metrics["answerOnly"] == metrics["costCount"] == 0
    assert metrics["totalTokens"] == 11656 and metrics["tokensPerPass"] == 11656 / 13
    assert metrics["p95Ms"] == 2750 and metrics["costPerPass"] is None
    assert {code: len(rows) for code, rows in groups(report).items()} == {
        "task_mismatch": 3, "reply_after_error": 4, "repeated_errors": 4, "tool_recovery": 2,
    }
    for group in report["findings"]:
        for case in group["cases"]:
            t = api.trace(tmp_path, case["id"])
            check, = [f for f in t["findings"] if f["code"] == group["code"]]
            assert group["title"] == check["title"]
            assert case == {"id": t["id"], **{k: check[k] for k in ("steps", "detail", "nextCheck")}}
    rows = [ref(t) for t in api.traces(tmp_path) if t["version"] == "1.7"]
    selected = api.monitor_insights(tmp_path, rows)
    assert selected["count"] == 8 and selected["metrics"]["pass"] == 6
    assert selected["metrics"]["tokensPerPass"] == 5828 / 6
    ids = {r["id"] for r in rows}
    assert all(c["id"] in ids for cases in groups(selected).values() for c in cases)
    assert "RF-" not in json.dumps(report) and stored(tmp_path) == before


def test_findings_follow_label_plan_review_and_redact_private_data(tmp_path, monkeypatch):
    text = """{"type":"turn.started"}
{"type":"item.completed","item":{"type":"command_execution","exit_code":1,"command":"PRIVATE"}}
{"type":"item.completed","item":{"type":"agent_message","text":"PRIVATE"}}
{"type":"turn.completed"}"""
    t = api.import_trace(tmp_path, text, "PRIVATE case", "PRIVATE version")
    assert t == api.trace(tmp_path, t["id"])
    assert [f["code"] for f in t["findings"]] == ["reply_after_error"]
    labelled = api.label_trace(tmp_path, **ref(t), prompt="PRIVATE input", expected="PRIVATE a", actual="PRIVATE b", use="none")
    assert [f["code"] for f in labelled["findings"]] == ["task_mismatch", "reply_after_error"]
    plan = api.plan_trace_change(tmp_path, **ref(labelled), kind="workflow", note="PRIVATE change")
    monkeypatch.setattr(trace_review, "review", lambda *a, **kw: {"finding": "PRIVATE review", "evidence": [2]})
    reviewed = api.review_trace(tmp_path, **ref(plan), agent="PRIVATE agent", preview=api.trace_message(tmp_path, t["id"]))
    assert reviewed["findings"] == plan["findings"] == labelled["findings"]
    assert reviewed == api.trace(tmp_path, t["id"])
    before = stored(tmp_path)
    assert all("findings" not in json.loads(raw) for row in before for raw in row)
    report = api.monitor_insights(tmp_path, [ref(reviewed)])
    assert "PRIVATE" not in json.dumps(report)
    assert "findings" not in api.traces(tmp_path)[0] and stored(tmp_path) == before
    with pytest.raises(Problem) as exc:
        api.monitor_insights(tmp_path, [ref(plan)])
    assert exc.value.code == "not_ready"
    api.remove_trace(tmp_path, **ref(reviewed))
    with pytest.raises(Problem) as exc:
        api.monitor_insights(tmp_path, [ref(reviewed)])
    assert exc.value.code == "not_found"


def test_recent_one_hundred_or_explicit_selection_never_silently_truncated(tmp_path):
    refs = []
    with traces.store(tmp_path, writing=True) as db:
        for i in range(101):
            parsed = api.preview_trace(result(duration_ms=i, total_cost_usd=i))
            refs.append(ref(traces.persist(db, traces.make(parsed, str(i), "v1"))))
    latest = api.monitor_insights(tmp_path)
    assert latest == api.monitor_insights(tmp_path, refs[:0:-1])
    assert latest["count"] == 100 and latest["metrics"]["totalCostUsd"] == 5050
    assert api.monitor_insights(tmp_path, refs[:100])["metrics"]["totalCostUsd"] == 4950
    first = refs[0]
    for invalid in (refs, [first, first], first, [None], [{}], [dict(first, id=2)],
                    [dict(first, revision=True)], [dict(first, revision=1.0)], [dict(first, revision="1")]):
        with pytest.raises(Problem):
            api.monitor_insights(tmp_path, invalid)


@pytest.mark.parametrize("bad", [None, False, True, "0.50", {}, [], -0.01, 2**53, float("nan"), float("inf")])
def test_invalid_claude_cost_is_missing_even_after_an_earlier_result(bad):
    stream = result(total_cost_usd=0.4) + "\n" + result(total_cost_usd=bad)
    assert "costUsd" not in api.preview_trace(stream)


def test_claude_cost_only_uses_the_final_result(tmp_path):
    first = result(total_cost_usd=0.25, duration_ms=100, usage=dict(input_tokens=20, output_tokens=5))
    for suffix in [result(), '{"type":"assistant","message":{"content":[]}}', '{"type":"res']:
        parsed = api.preview_trace(first + "\n" + suffix)
        assert "costUsd" not in parsed
        assert parsed["inputTokens"] is parsed["outputTokens"] is parsed["durationMs"] is None
    text = first + "\n" + result(total_cost_usd=0.5, usage=dict(input_tokens=4, output_tokens=2), duration_ms=20)
    t = api.import_trace(tmp_path, text, "case", "v1")
    assert t["costUsd"] == api.traces(tmp_path)[0]["costUsd"] == api.trace(tmp_path, t["id"])["costUsd"] == 0.5
    metrics = api.monitor_insights(tmp_path)["metrics"]
    assert metrics["totalCostUsd"] == 0.5 and metrics["totalTokens"] == 6
    assert metrics["unverified"] == 1 and metrics["pass"] == 0
    assert metrics["costPerPass"] is metrics["tokensPerPass"] is None


@pytest.mark.parametrize("suffix", ['{"type":"turn.started"}', '{"type":"turn.st'])
def test_unfinished_codex_turn_cannot_inherit_the_previous_token_total(tmp_path, suffix):
    text = """{"type":"turn.started"}
{"type":"turn.completed","usage":{"input_tokens":20,"output_tokens":5}}
"""
    complete = api.preview_trace(text)
    assert (complete["inputTokens"], complete["outputTokens"]) == (20, 5)
    run = api.import_trace(tmp_path, text + suffix, "unfinished", "v1")
    assert run["status"] == "unknown" and run["inputTokens"] is run["outputTokens"] is None
    report = api.monitor_insights(tmp_path)
    assert report["metrics"]["tokenCount"] == 0 and report["metrics"]["totalTokens"] is None
    assert set(groups(report)) == {"incomplete"}


def test_missing_measurements_are_distinct_from_zero_and_unknown_tools(tmp_path):
    text = result(total_cost_usd=0, usage=dict(input_tokens=0, output_tokens=0), duration_ms=0)
    t = api.import_trace(tmp_path, text, "case", "v1")
    api.label_trace(tmp_path, **ref(t), prompt="question", expected="a", actual="a", use="none")
    metrics = api.monitor_insights(tmp_path)["metrics"]
    assert metrics["totalCostUsd"] == metrics["costPerPass"] == metrics["tokensPerPass"] == metrics["p95Ms"] == 0
    partial = '{"type":"item.started","item":{"type":"command_execution","id":"pending"}}\n{"type":"turn.failed"}'
    api.import_trace(tmp_path, partial, "interrupted", "v2")
    report = api.monitor_insights(tmp_path)
    metrics = report["metrics"]
    assert metrics["toolCalls"] == metrics["unknownTools"] == metrics["runtimeErrors"] == 1
    assert metrics["toolErrors"] == metrics["fail"] == 0 and metrics["unverified"] == 1
    assert metrics["elapsedCount"] == metrics["costCount"] == metrics["tokenCount"] == 1
    assert metrics["totalTokens"] is metrics["totalCostUsd"] is metrics["tokensPerPass"] is metrics["costPerPass"] is None
    assert set(groups(report)) == {"runtime_error", "incomplete"}


def test_failed_external_check_overrides_text_match_and_counts_all_costs(tmp_path):
    api.example_traces(tmp_path)
    answers = [dict(id=f"RF-{i:03}", response="settled", verdict=verdict, costUsd=0.1, inputTokens=5, outputTokens=1)
               for i, verdict in ((11, "fail"), (12, "pass"))]
    api.score_traces(tmp_path, "1.7", "check", api.regression_suite(tmp_path, "1.7")["stamp"], answers)
    rows = [ref(t) for t in api.traces(tmp_path) if t["version"] == "check"]
    report = api.monitor_insights(tmp_path, rows)
    metrics = report["metrics"]
    assert metrics["pass"] == metrics["fail"] == 1 and metrics["answerOnly"] == metrics["externalChecks"] == 2
    assert metrics["costPerPass"] == 0.2 and metrics["tokensPerPass"] == 12
    assert set(groups(report)) == {"failed_task"} and groups(report)["failed_task"][0]["steps"] == []


@pytest.mark.parametrize("baseline,high,flag", [(0, 5000, False), (100, 999, False), (100, 1000, True),
                                                (500, 1499, False), (500, 1500, True)])
def test_outliers_require_five_comparable_measurements_and_both_thresholds(tmp_path, baseline, high, flag):
    rows = []
    for i, n in enumerate([baseline] * 4 + [high]):
        text = result(usage=dict(input_tokens=n // 2, output_tokens=n - n // 2), duration_ms=n)
        rows.append(ref(api.import_trace(tmp_path, text, str(i), "PRIVATE")))
    assert groups(api.monitor_insights(tmp_path, rows[1:])) == {}
    partial = api.import_trace(tmp_path, result(usage=dict(input_tokens=baseline)), "partial", "PRIVATE")
    assert groups(api.monitor_insights(tmp_path, [*rows[1:], ref(partial)])) == {}
    report = api.monitor_insights(tmp_path)
    assert set(groups(report)) == ({"token_outlier", "duration_outlier"} if flag else set())
    for cases in groups(report).values():
        case, = cases
        assert case["id"] == rows[-1]["id"] and case["steps"] == []
        assert "PRIVATE" not in case["detail"] and case["nextCheck"]


def test_each_outlier_uses_only_its_own_measurement(tmp_path):
    for i in range(4):
        text = result(duration_ms=500, usage=dict(input_tokens=150, output_tokens=50))
        api.import_trace(tmp_path, text, str(i), "v1")
    long_run = api.import_trace(tmp_path, result(duration_ms=1500), "slow", "v1")
    tokens = api.import_trace(tmp_path, result(usage=dict(input_tokens=900, output_tokens=100)), "long", "v1")
    report = api.monitor_insights(tmp_path)
    assert report["metrics"]["elapsedCount"] == report["metrics"]["tokenCount"] == 5
    assert report["metrics"]["totalTokens"] is None
    assert {k: [c["id"] for c in cases] for k, cases in groups(report).items()} == {
        "duration_outlier": [long_run["id"]], "token_outlier": [tokens["id"]],
    }


@pytest.mark.parametrize("different", [dict(source="codex"), dict(version="v2"), dict(example=True), dict(answerOnly=True)])
def test_source_version_example_and_answer_only_are_separate_peer_groups(tmp_path, different):
    with traces.store(tmp_path, writing=True) as db:
        for i, value in enumerate([100] * 4 + [3000]):
            parsed = api.preview_trace(result(usage=dict(input_tokens=value, output_tokens=0), duration_ms=value))
            trace = traces.make(parsed, str(i), "v1")
            if i == 4:
                trace.update(different)
            traces.persist(db, trace)
    assert groups(api.monitor_insights(tmp_path)) == {}
