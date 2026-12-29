"""Exercise the actual benchmark worker with a private, loopback-only chat endpoint."""

import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bluefold import api, traces
from bluefold.engine import Problem, tasks

KEY_ENV = "BLUEFOLD_GPU_TEST_KEY"
SECRET = "private-test-token"
REFERENCE = "PRIVATE_reference"
WRONG = "PRIVATE_miss"


class Chat(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), body))
        self.server.started.set()
        self.server.gate.wait(15)
        prompt = body["messages"][0]["content"]
        model = body["model"]
        correct = prompt in (("PRIVATE_0", "PRIVATE_3") if model == "baseline" else ("PRIVATE_1", "PRIVATE_2", "PRIVATE_3"))
        correct = self.server.overrides.get((model, prompt), correct)
        answer = REFERENCE if correct else WRONG
        finish = "length" if prompt in self.server.capped else "stop"
        response = dict(choices=[dict(message=dict(role="assistant", content=answer), finish_reason=finish)],
                        usage=dict(prompt_tokens=10, completion_tokens=2))
        failed = model in self.server.errors or prompt in self.server.errors
        data = json.dumps(dict(error="PRIVATE_provider_error") if failed else response).encode()
        self.send_response(503 if failed else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv(KEY_ENV, SECRET)
    with ThreadingHTTPServer(("127.0.0.1", 0), Chat) as host:
        host.calls = []
        host.errors = set()
        host.capped = set()
        host.overrides = {}
        host.started = threading.Event()
        host.gate = threading.Event()
        host.gate.set()
        thread = threading.Thread(target=host.serve_forever, args=(.02,), daemon=True)
        thread.start()
        try:
            yield host
        finally:
            host.gate.set()
            host.shutdown()
            thread.join()


@pytest.fixture
def config(server):
    def side(name, limit):
        url = f"http://127.0.0.1:{server.server_port}/v1"
        key = api.add_model_server(name, url, name.lower(), KEY_ENV)["id"]
        return dict(target=dict(server=key), maxTokens=limit, temperature=.2, inputPrice=1, outputPrice=2)

    return dict(before=side("Baseline", 32), after=side("Candidate", 64))


def suite(place, count=4):
    api.import_agent_run(place, "suite", [
        dict(id=f"case-{i}", prompt=f"PRIVATE_{i}", expected=REFERENCE, response="PRIVATE_prior")
        for i in range(count)
    ])


def relabel(place):
    row = api.traces(place)[0]
    api.label_trace(place, row["id"], row["revision"], "PRIVATE_edited", "changed", "different", "regression")


def start(place, config):
    stamp = api.benchmark_preview(place, config)["stamp"]
    return api.run_benchmark(place, config, stamp, approved=True)["id"]


def finished(place, key, state):
    task = api.task(key, wait=15)
    assert task["state"] == state, task
    result = api.benchmark_result(place, key)
    assert result["state"] == state, result
    assert SECRET not in json.dumps([task, result])
    return result


def test_reviewed_workload_and_measured_repeats(place, server, config):
    suite(place)
    config.update(version="suite", repeats=2, warmup=1, concurrency=2)
    options = api.benchmark_options(place)
    assert options["versions"] == [dict(version="suite", cases=4, sample=False)]
    assert len(options["servers"]) == 2 and all(s["ready"] for s in options["servers"])
    assert "PRIVATE_" not in json.dumps(options)
    preview = api.benchmark_preview(place, config)
    assert preview["requests"] == 18 and preview["maxOutputTokens"] == 9 * (32 + 64)
    assert preview["cases"] == [dict(name=f"case-{i}", prompt=f"PRIVATE_{i}") for i in range(4)]
    assert all(value not in json.dumps(preview) for value in (REFERENCE, "PRIVATE_prior", SECRET))
    assert not server.calls
    key = api.run_benchmark(place, config, preview["stamp"], approved=True)["id"]
    result = finished(place, key, "done")
    assert not result["stale"] and result["done"] == result["total"] == len(server.calls) == 18
    assert "PRIVATE_" not in json.dumps(result)
    # Each wave must finish before the other model starts. Warm up once per model.
    assert [body["model"] for _, _, body in server.calls] == [
        "baseline" if side == "b" else "candidate" for side in "bc" + "bbccccbb" + "ccbbbbcc"
    ]
    for path, auth, body in server.calls:
        assert path == "/v1/chat/completions" and auth == "Bearer " + SECRET
        prompt = body["messages"][0]["content"]
        assert prompt in {row["prompt"] for row in preview["cases"]}
        assert body == dict(model=body["model"], messages=[dict(role="user", content=prompt)], stream=False,
                            max_tokens=32 if body["model"] == "baseline" else 64, temperature=.2)

    summary = result["summary"]
    assert summary["paired"] == summary["expected"] == 8
    assert summary["fixed"] == 4 and summary["regressed"] == 2 and summary["status"] == "attention"
    assert summary["cases"][0]["firstRegression"] == 0
    for side, passes in (("before", 4), ("after", 6)):
        row = summary[side]
        assert row["count"] == 8 and row["passed"] == passes
        assert row["totalTokens"] == 96 and row["tokensPerPass"] == 96 / passes
        assert row["costPerPass"] == pytest.approx(8 * .000014 / passes)
        assert 0 < row["p50Ms"] <= row["p95Ms"]
        assert row["requestsPerSecond"] > 0 and row["outputTokensPerSecond"] == pytest.approx(2 * row["requestsPerSecond"])
    case = api.benchmark_case(place, key, 0, 1)
    assert case["name"] == "case-0" and case["prompt"] == "PRIVATE_0" and case["expected"] == REFERENCE
    assert case["before"]["response"] == REFERENCE and case["after"]["response"] == WRONG
    assert case["before"]["status"] == "passed" and case["after"]["status"] == "failed"
    for item, attempt in ((True, 0), (-1, 0), (4, 1), (1, -1), (0, 2)):
        with pytest.raises(Problem):
            api.benchmark_case(place, key, item, attempt)
    assert api.run_benchmark(place, config, preview["stamp"], approved=True) == dict(id=key)
    assert api.benchmark_preview(place, config)["stamp"] != preview["stamp"]
    assert len(server.calls) == 18 and len(api.traces(place)) == 4
    relabel(place)
    stale = api.benchmark_result(place, key)
    assert stale["stale"] and stale["summary"] == summary
    assert api.benchmark_case(place, key, 0, 1) == dict(case, prompt=None, expected=None)


def test_usage_across_loads_and_pricing_methods(place, config, server, monkeypatch):
    config.update(optimization=dict(levels=[1, 2]), warmup=1)
    config["before"].update(hourlyPrice=3, inputPrice=None, outputPrice=None)
    key = start(place, config)
    result = finished(place, key, "done")
    levels = result["optimization"]["levels"]
    cost = sum(row["summary"][side]["totalCostUsd"] for row in levels for side in ("before", "after"))
    assert len(server.calls) == 36
    monkeypatch.delenv(KEY_ENV)
    # No provider probe, new network request, or reading of the API key is needed.
    empty = dict(count=0, tokenCount=0, totalTokens=None, costCount=0, totalCostUsd=None)
    usage = api.usage_overview(place)
    assert usage["project"]["traces"] == empty
    assert usage["project"]["inference"] == dict(count=32, tokenCount=32, totalTokens=32 * 12,
                                               costCount=32, totalCostUsd=pytest.approx(cost))
    assert "PRIVATE_" not in json.dumps(usage)
    assert len(server.calls) == 36
    api.remove_benchmark(place, key)
    assert api.usage_overview(place)["project"]["inference"] == empty


def test_usage_keeps_known_amounts_when_a_request_fails(place, config, server):
    suite(place)
    config.update(version="suite")
    server.errors.add("PRIVATE_2")
    config["after"].update(inputPrice=None, outputPrice=None)
    key = start(place, config)
    result = finished(place, key, "done")
    assert result["summary"]["before"]["totalCostUsd"] is None
    # Six of eight requests reported tokens. Only the baseline was priced.
    usage = api.usage_overview(place)["project"]
    assert usage["traces"] == dict(count=4, tokenCount=0, totalTokens=None, costCount=0, totalCostUsd=None)
    assert usage["inference"] == dict(count=8, tokenCount=6, totalTokens=6 * 12,
                                      costCount=3, totalCostUsd=pytest.approx(3 * .000014))


def test_approval_binds_project_destination_settings_and_workload(place, server, config):
    stamp = api.benchmark_preview(place, config)["stamp"]
    other = place / "other"
    other.mkdir()
    for approved in (False, 1, "true"):
        with pytest.raises(Problem, match="approve"):
            api.run_benchmark(place, config, stamp, approved=approved)
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(other, config, stamp, approved=True)
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, dict(config, repeats=2), stamp, approved=True)
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, config, "invalid", approved=True)
    suite(place)
    config.update(version="suite")
    stamp = api.benchmark_preview(place, config)["stamp"]
    relabel(place)
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, config, stamp, approved=True)
    stamp = api.benchmark_preview(place, config)["stamp"]
    file = place / "home/model-servers.json"
    profiles = json.loads(file.read_text())
    profiles[config["before"]["target"]["server"]]["model"] = "replaced"
    file.write_text(json.dumps(profiles))
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, config, stamp, approved=True)
    assert not server.calls and not api.recent_benchmarks(place)


@pytest.mark.parametrize("interrupt", ["cancel", "edit", "reserve"])
def test_active_request_can_finish_but_next_wave_is_blocked(place, server, config, new, interrupt):
    suite(place)
    config.update(version="suite")
    stamp = api.benchmark_preview(place, config)["stamp"]
    server.gate.clear()
    key = api.run_benchmark(place, config, stamp, approved=True)["id"]
    try:
        assert server.started.wait(10)
        assert api.run_benchmark(place, config, stamp, approved=True) == dict(id=key)
        assert api.benchmark_result(place, key)["state"] == "running"
        assert api.recent_benchmarks(place)[0]["status"] == "running"
        request = json.loads((tasks.place(key) / "request.json").read_text())
        assert request == dict(project=str(place.resolve()), stamp=stamp)
        with pytest.raises(Problem, match="Stop"):
            api.remove_benchmark(place, key)
        if interrupt == "cancel":
            copy = place / "copied"
            shutil.copytree(place / "eval", copy / "eval")
            assert api.benchmark_result(copy, key)["state"] == "failed"
            api.cancel_benchmark(copy, key)
            assert not (tasks.place(key) / "cancel").exists()
            api.cancel_benchmark(place, key)
        elif interrupt == "edit":
            relabel(place)
        else:
            # A training run reserves the next question while the first request is in flight.
            test = place / "test.jsonl"
            test.write_text(test.read_text().replace("test question 0", "PRIVATE_1"))
            new()
    finally:
        server.gate.set()
    result = finished(place, key, "cancelled" if interrupt == "cancel" else "failed")
    if interrupt == "reserve":
        assert "test" in result["reason"].lower()
    else:
        assert result["stale"] == (interrupt == "edit")
    assert result["done"] == len(server.calls) == 1 and result["summary"]["paired"] == 0
    case = api.benchmark_case(place, key, 0, 0)
    assert case["before"]["status"] == "passed" and case["after"] is None


def test_archive_restore_remove_keeps_original_evidence(place, config):
    suite(place)
    evidence = api.traces(place)
    key = start(place, dict(config, version="suite"))
    finished(place, key, "done")

    def entry():
        return next(row for row in api.project_experiments(place) if row["id"] == key)

    row = entry()
    assert row["workspace"] == "inference" and row["kind"] == "benchmark" and row["status"] == "attention"
    assert row["ref"] == dict(benchmarkId=key) and "PRIVATE_" not in json.dumps(row)
    api.organize_experiment(place, key, row["stamp"], "archive")
    assert entry()["archived"] and not api.recent_benchmarks(place)
    api.organize_experiment(place, key, entry()["stamp"], "restore")
    assert api.recent_benchmarks(place)[0]["id"] == key
    assert api.remove_benchmark(place, key) == dict(removed=True)
    assert not api.recent_benchmarks(place) and not any(item["id"] == key for item in api.project_experiments(place))
    with pytest.raises(Problem, match="no longer"):
        api.benchmark_case(place, key, 0, 0)
    with traces.store(place) as db:
        assert not db.execute("SELECT 1 FROM benchmark_answers").fetchone()
        assert not db.execute("SELECT 1 FROM experiment_flags").fetchone()
    assert api.traces(place) == evidence


def test_capped_and_http_errors_are_never_scored_or_retried(place, server, config):
    suite(place)
    server.capped.add("PRIVATE_0")
    server.errors.add("PRIVATE_1")
    key = start(place, dict(config, version="suite"))
    result = finished(place, key, "done")
    assert result["done"] == len(server.calls) == 8
    summary = result["summary"]
    assert summary["status"] == "incomplete" and summary["paired"] == 2
    for side in ("before", "after"):
        assert summary[side]["error"] == summary[side]["capped"] == 1
        assert summary[side]["costPerPass"] is None
        assert api.benchmark_case(place, key, 0, 0)[side]["status"] == "capped"
        error = api.benchmark_case(place, key, 1, 0)[side]
        assert "503" in error["error"] and not error["response"]
        assert "PRIVATE_provider_error" not in json.dumps(error)


@pytest.mark.parametrize("warmup", [0, 1])
def test_early_stop_on_repeated_errors_or_failed_warmup(place, server, config, warmup):
    server.errors.add("baseline")
    key = start(place, dict(config, warmup=warmup))
    result = finished(place, key, "failed")
    assert "503" in result["reason"] and "PRIVATE_provider_error" not in json.dumps(result)
    assert result["done"] == len(server.calls) < result["total"]
    if warmup:
        assert len(server.calls) == 1 and result["summary"] is None
    else:
        assert result["summary"]["before"]["error"] == 3
        assert result["summary"]["before"]["p95Ms"] is None
        assert result["summary"]["status"] == "incomplete"


def test_reserved_test_question_cannot_be_benchmarked(place, new, server, config):
    new()
    api.import_agent_run(place, "suite", [dict(id="case", prompt="test question 0", expected="yes", response="no")])
    with pytest.raises(Problem, match="reserved test") as exc:
        api.benchmark_preview(place, dict(config, version="suite"))
    assert exc.value.code == "test_questions" and not server.calls


def test_request_budget_includes_warmups_and_both_models(place, config, server):
    suite(place, count=50)
    config.update(version="suite", repeats=5)
    assert api.benchmark_preview(place, config)["requests"] == 500
    with pytest.raises(Problem, match="500"):
        api.benchmark_preview(place, dict(config, warmup=1))
    assert not server.calls


def test_invalid_limits_and_unavailable_key_never_contact_server(place, config, server, monkeypatch):
    for changes in (dict(repeats=0), dict(repeats=True), dict(timeout=121), dict(warmup=-1), dict(concurrency=9), dict(raw=True)):
        with pytest.raises(Problem):
            api.benchmark_preview(place, dict(config, **changes))
    for changes in (dict(inputPrice=None), dict(inputPrice=-1), dict(maxTokens=4097), dict(temperature=float("nan")),
                    dict(target=dict(server="missing")), dict(target=dict(address="http://127.0.0.1:1"))):
        with pytest.raises(Problem):
            api.benchmark_preview(place, dict(config, after=dict(config["after"], **changes)))
    monkeypatch.delenv(KEY_ENV)
    assert not any(s["ready"] for s in api.benchmark_options(place)["servers"])
    with pytest.raises(Problem, match=KEY_ENV):
        api.benchmark_preview(place, config)
    assert not server.calls


def test_stop_after_three_errors_even_if_last_reply_in_wave_succeeded(place, server, config):
    suite(place)
    server.errors.update(("PRIVATE_0", "PRIVATE_1", "PRIVATE_2"))
    key = start(place, dict(config, version="suite", concurrency=4))
    result = finished(place, key, "failed")
    assert result["done"] == len(server.calls) == 4
    assert result["summary"]["before"]["error"] == 3
    assert api.benchmark_case(place, key, 3, 0)["before"]["status"] == "passed"
    assert "503" in result["reason"]


def test_interrupted_launch_is_removable_after_startup_grace_period(place, server, config, monkeypatch):
    # Simulate a client exiting between writing the project row and starting the task.
    monkeypatch.setattr(tasks, "begin", lambda *args, **kwargs: None)
    key = start(place, config)
    assert api.benchmark_result(place, key)["state"] == "waiting"
    with pytest.raises(Problem, match="Stop"):
        api.remove_benchmark(place, key)
    with traces.store(place, writing=True) as db:
        db.execute("UPDATE inference_benchmarks SET record=json_set(record,'$.createdAt',?)", ("2020-01-01T00:00:00+00:00",))
    assert api.benchmark_result(place, key)["state"] == "failed"
    assert api.remove_benchmark(place, key) == dict(removed=True)
    assert not server.calls


def test_saved_identity_must_match_project_key(place, config, monkeypatch):
    monkeypatch.setattr(tasks, "begin", lambda *args, **kwargs: None)
    key = start(place, config)
    with traces.store(place, writing=True) as db:
        db.execute("UPDATE inference_benchmarks SET record=json_set(record,'$.id',?)", ("benchmark-" + "0" * 32,))
    with pytest.raises(Problem, match="ID"):
        api.cancel_benchmark(place, key)
    with pytest.raises(Problem, match="ID"):
        api.recent_benchmarks(place)


def test_verify_optimization_requires_fresh_approval_and_matches_settings(place, server, config):
    suite(place)
    config.update(version="suite", repeats=2, warmup=1, optimization=dict(levels=[1, 2], goal="latency", minPassRate=50))
    config["after"].update(target=config["before"]["target"], inputPrice=.5, outputPrice=1)
    original = finished(place, start(place, config), "done")
    key = original["id"]
    reviewed = dict(original["config"], confirmOf=key, optimization=dict(config["optimization"], goal="cost"))
    preview = api.benchmark_preview(place, reviewed)
    assert preview["verification"]["choice"] == dict(side="after", level=1)
    assert preview["requests"] == len(server.calls) == 36
    with pytest.raises(Problem, match="approve"):
        api.run_benchmark(place, reviewed, preview["stamp"])
    for patch in (dict(after=dict(reviewed["after"], inputPrice=7)), dict(timeout=45), dict(repeats=1),
                  dict(optimization=dict(reviewed["optimization"], levels=[1, 3]))):
        with pytest.raises(Problem, match="settings changed"):
            api.benchmark_preview(place, dict(reviewed, **patch))
    with pytest.raises(Problem, match="recommendation"):
        api.benchmark_preview(place, dict(reviewed, optimization=dict(reviewed["optimization"], minPassRate=90)))
    assert len(server.calls) == 36
    repeat = api.run_benchmark(place, reviewed, preview["stamp"], approved=True)["id"]
    result = finished(place, repeat, "done")
    assert len(server.calls) == 72
    check = result["verification"]
    assert check["status"] == "confirmed" and check["goal"] == "cost"
    assert check["original"] == check["repeat"] == dict(selected=.000014, reference=.000028, passed=4, expected=8)
    assert check["lost"] == [] and "PRIVATE" not in json.dumps(check)
    assert api.benchmark_result(place, key) == original
    assert api.recent_benchmarks(place)[0]["detail"].startswith("Verification")
    api.remove_benchmark(place, key)
    assert api.benchmark_result(place, repeat)["verification"]["status"] == "inconclusive"
    with pytest.raises(Problem, match="no longer"):
        api.run_benchmark(place, reviewed, preview["stamp"], approved=True)
    assert len(server.calls) == 72


def test_verification_cannot_confirm_missing_grades_or_changed_suite(place, server, config):
    suite(place)
    config.update(version="suite", optimization=dict(levels=[1, 2], goal="cost", minPassRate=50))
    original = finished(place, start(place, config), "done")
    reviewed = dict(config, confirmOf=original["id"])
    server.capped.add("PRIVATE_1")
    repeat = finished(place, start(place, reviewed), "done")
    assert repeat["verification"]["status"] == "inconclusive"
    assert "grade" in repeat["verification"]["reason"]
    relabel(place)
    with pytest.raises(Problem, match="workload"):
        api.benchmark_preview(place, reviewed)
    assert "workload" in api.benchmark_result(place, repeat["id"])["verification"]["reason"]
    assert len(server.calls) == 32


def test_verification_detects_replaced_passes_even_when_winner_and_count_match(place, server, config):
    suite(place)
    config.update(version="suite", repeats=2, optimization=dict(levels=[1, 2], goal="cost", minPassRate=50))
    server.overrides = {("candidate", "PRIVATE_0"): True, ("candidate", "PRIVATE_2"): False}
    first = finished(place, start(place, config), "done")
    server.overrides = {("candidate", "PRIVATE_0"): True, ("candidate", "PRIVATE_1"): False}
    second = finished(place, start(place, dict(config, confirmOf=first["id"])), "done")
    assert second["optimization"]["recommendation"] == first["optimization"]["recommendation"] == dict(side="after", level=1)
    check = second["verification"]
    assert check["original"] == check["repeat"]
    assert check["status"] == "regressed"
    assert check["lost"] == [dict(case=1, attempt=0), dict(case=1, attempt=1)]
    assert "PRIVATE_" not in json.dumps(check)


def test_verification_rejects_original_pass_lost_by_both_sides(place, server, config):
    suite(place)
    config.update(version="suite", optimization=dict(levels=[1, 2], goal="cost", minPassRate=50))
    server.overrides = {("candidate", "PRIVATE_0"): True, ("candidate", "PRIVATE_2"): False}
    first = finished(place, start(place, config), "done")
    server.overrides = {("baseline", "PRIVATE_0"): False, ("baseline", "PRIVATE_1"): True}
    second = finished(place, start(place, dict(config, confirmOf=first["id"])), "done")
    assert second["optimization"]["recommendation"] == first["optimization"]["recommendation"] == dict(side="after", level=1)
    check = second["verification"]
    assert check["original"] == check["repeat"]
    assert check["status"] == "regressed"
    assert check["lost"] == [dict(case=0, attempt=0)]


def test_verification_blocks_saved_pick_missing_original_baseline_pass(place, server, config):
    suite(place)
    config.update(version="suite", optimization=dict(levels=[1, 2], goal="cost", minPassRate=50))
    server.overrides = {("candidate", "PRIVATE_0"): True, ("candidate", "PRIVATE_2"): False}
    first = finished(place, start(place, config), "done")
    # Simulate stale answer records with unchanged totals and an unchanged saved ranking.
    with traces.store(place, writing=True) as db:
        db.execute("""UPDATE benchmark_answers SET answer=json_set(answer, '$.status',
                      CASE item WHEN 0 THEN 'failed' WHEN 2 THEN 'passed' END)
                      WHERE benchmark=? AND side='after' AND attempt=0 AND item IN (0, 2)""", (first["id"],))
    with pytest.raises(Problem, match="lost baseline passes"):
        api.benchmark_preview(place, dict(config, confirmOf=first["id"]))
    assert len(server.calls) == 16


def test_verification_checks_every_saved_grade_and_handles_corruption(place, server, config):
    suite(place)
    config.update(version="suite", repeats=2, optimization=dict(levels=[1, 2], goal="cost", minPassRate=50))
    first = finished(place, start(place, config), "done")
    reviewed = dict(config, confirmOf=first["id"])
    second = finished(place, start(place, reviewed), "done")
    assert second["verification"]["status"] == "confirmed"
    assert second["verification"]["choice"]["level"] == 1

    # Slot 3 belongs to the second attempt at concurrency 2, outside the winning point.
    for changed in ("{", "{}", "null", '{"status":[]}', '{"status":"passed"}'):
        with traces.store(place, writing=True) as db:
            db.execute("""UPDATE benchmark_answers SET answer=?
                          WHERE benchmark=? AND side='after' AND item=0 AND attempt=3""", (changed, second["id"]))
        check = api.benchmark_result(place, second["id"])["verification"]
        assert check["status"] == "inconclusive" and "saved grades" in check["reason"]
    preview = api.benchmark_preview(place, reviewed)
    with traces.store(place, writing=True) as db:
        db.execute("""DELETE FROM benchmark_answers
                      WHERE benchmark=? AND side='before' AND item=0 AND attempt=2""", (first["id"],))
    with pytest.raises(Problem, match="saved grades"):
        api.benchmark_preview(place, reviewed)
    with pytest.raises(Problem, match="saved grades"):
        api.run_benchmark(place, reviewed, preview["stamp"], approved=True)
    assert len(server.calls) == 64
