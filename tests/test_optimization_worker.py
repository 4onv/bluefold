"""Exercise an approved optimization from preview through the detached worker."""

import json
import shlex
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bluefold import api, platforms, traces
from bluefold.engine import Problem

pytestmark = pytest.mark.skipif(platforms.WINDOWS, reason="The Windows client opens saved results only")


class Endpoint(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        question = body["messages"][0]["content"]
        model = body["model"]
        with self.server.lock:
            self.server.calls.append(body)
            self.server.counts[model, question] += 1
            occurrence = self.server.counts[model, question]
            if self.server.stop_at == len(self.server.calls):
                self.server.paused.set()
        if self.server.paused.is_set():
            self.server.resume.wait(15)
        usage = dict(prompt_tokens=occurrence, completion_tokens=1)
        label = "PRIVATE_label"
        self.send_response(200)
        if body["stream"]:
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n')
            if question == "question-1":
                # Hold a measured request at each level until the sampler has
                # completed a reading. Warmup always uses question-0.
                marker = self.server.marker
                start = marker.read_bytes().count(b"sample") if marker.exists() else 0
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    if marker.exists() and marker.read_bytes().count(b"sample") >= start + 2:
                        break
                    time.sleep(.01)
            events = [dict(choices=[dict(delta=dict(content=label))]),
                      dict(choices=[dict(delta={}, finish_reason="stop")]), dict(choices=[], usage=usage)]
            for event in events:
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = dict(choices=[dict(message=dict(content=label), finish_reason="stop")], usage=usage)
            self.wfile.write(json.dumps(response).encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def host(place, monkeypatch):
    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        server.calls, server.lock, server.counts = [], threading.Lock(), Counter()
        server.paused, server.resume, server.stop_at = threading.Event(), threading.Event(), None
        server.marker = place / "gpu-sampled"
        sampler = place / "nvidia-smi"
        sampler.write_text(f"""#!/bin/sh
echo sample >> {shlex.quote(str(server.marker))}
echo '0, Stand-in GPU, 1224, 4096, 58'
""")
        sampler.chmod(0o700)
        monkeypatch.setenv("PATH", str(place))
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.resume.set()
            server.shutdown()
            thread.join()


@pytest.fixture
def settings(host, place):
    api.import_agent_run(place, "tasks", [
        dict(id=f"t{i}", prompt=f"question-{i}", expected="PRIVATE_label", response="previous") for i in range(3)
    ])
    url = f"http://127.0.0.1:{host.server_port}/v1"

    def target(name):
        return dict(server=api.add_model_server(name, url, name)["id"])

    return dict(version="tasks", warmup=1, repeats=2,
                optimization=dict(levels=[1, 3], gpu=True, stream=True, goal="cost", minPassRate=100),
                before=dict(target=target("Original"), quantization="PRIVATE_BF16", maxTokens=32, hourlyPrice=50),
                after=dict(target=target("Smaller"), quantization="PRIVATE_Q4", maxTokens=8,
                           servingNote="PRIVATE_note", inputPrice=1, outputPrice=2))


def test_worker_measures_each_level_and_saves_reviewable_evidence(host, settings, place):
    evidence = api.traces(place)
    preview = api.benchmark_preview(place, settings)
    assert preview["requests"] == 28
    assert preview["maxOutputTokens"] == 14 * (32 + 8)
    assert any("nvidia-smi" in warning for warning in preview["warnings"])
    stamp = preview["stamp"]
    with pytest.raises(Problem):
        api.run_benchmark(place, settings, stamp)
    for changed in (dict(optimization=dict(settings["optimization"], gpu=False)),
                    dict(optimization=dict(settings["optimization"], stream=False)),
                    dict(optimization=dict(settings["optimization"], levels=[1, 2])),
                    dict(before=dict(settings["before"], hourlyPrice=5)),
                    dict(after=dict(settings["after"], quantization="Q8"))):
        with pytest.raises(Problem):
            api.run_benchmark(place, dict(settings, **changed), stamp, approved=True)
    assert not host.calls and not host.marker.exists()
    job = api.run_benchmark(place, settings, stamp, approved=True)
    assert api.run_benchmark(place, settings, stamp, approved=True) == job
    key = job["id"]
    status = api.task(key, wait=30)
    assert status["state"] == "done", status
    assert api.run_benchmark(place, settings, stamp, approved=True) == job
    result = api.benchmark_result(place, key)
    assert result["state"] == "done" and result["total"] == result["done"] == len(host.calls) == 28
    assert result["config"]["after"]["servingNote"] == "PRIVATE_note"
    assert host.marker.exists()
    assert "PRIVATE_" not in json.dumps(host.calls)
    assert all(c["stream"] and c["stream_options"]["include_usage"] for c in host.calls)
    assert host.counts["Original", "question-0"] == host.counts["Smaller", "question-0"] == 6
    report = result["optimization"]
    assert report["recommendation"] == dict(side="after", level=1)
    assert [row["level"] for row in report["levels"]] == [1, 3]
    for i, row in enumerate(report["levels"]):
        summary = row["summary"]
        assert summary["paired"] == summary["expected"] == 6
        before, after = summary["before"], summary["after"]
        assert before["quantization"] == "PRIVATE_BF16" and after["quantization"] == "PRIVATE_Q4"
        assert before["totalCostUsd"] == pytest.approx(before["activeSeconds"] * 50 / 3600)
        assert before["costPerPass"] == pytest.approx(before["totalCostUsd"] / 6)
        # The loopback server counts each question separately. Warmups affect
        # the first question's counter but are excluded from the measured cost.
        inputs = 11 if i == 0 else 25
        assert after["totalCostUsd"] == pytest.approx((inputs + 12) / 1_000_000)
        for metrics in (before, after):
            assert metrics["ttftCount"] == 6
            assert 0 < metrics["p50TtftMs"] <= metrics["p95TtftMs"] <= metrics["p95Ms"]
            assert metrics["gpu"]["samples"] >= 1
            assert metrics["gpu"]["devices"][0]["peakMemoryMiB"] == 1224
        for attempt in (0, 1):
            pair = api.benchmark_case(place, key, 1, attempt, level=row["level"])
            for side in ("before", "after"):
                assert pair[side]["inputTokens"] == i * 2 + attempt + 1
                assert pair[side]["ttftMs"] > 0
    for level in (None, 0, 2, True):
        with pytest.raises(Problem, match="level"):
            api.benchmark_case(place, key, 0, 0, level=level)
    entry = next(item for item in api.project_experiments(place) if item["id"] == key)
    assert entry["kind"] == "optimization" and entry["status"] == "review"
    assert "PRIVATE_" not in json.dumps(entry)
    api.organize_experiment(place, key, entry["stamp"], "archive")
    assert not api.recent_benchmarks(place)
    api.remove_benchmark(place, key)
    assert all(e["id"] != key for e in api.project_experiments(place))
    with traces.store(place) as db:
        assert not db.execute("SELECT 1 FROM benchmark_answers WHERE benchmark=?", (key,)).fetchone()
    assert api.traces(place) == evidence


@pytest.mark.parametrize("change", ["cancel", "relabel"])
def test_interrupted_sweep_never_recommends_a_partial_result(change, host, settings, place):
    settings.update(repeats=1, warmup=0)
    settings["optimization"].update(gpu=False, stream=False)
    host.stop_at = 7  # First request in the second concurrency level
    stamp = api.benchmark_preview(place, settings)["stamp"]
    key = api.run_benchmark(place, settings, stamp, approved=True)["id"]
    try:
        assert host.paused.wait(10)
        assert api.benchmark_result(place, key)["state"] == "running"
        if change == "cancel":
            api.cancel_benchmark(place, key)
        else:
            row = api.traces(place)[0]
            api.label_trace(place, row["id"], row["revision"], "changed", "answer", "previous", "regression")
    finally:
        host.resume.set()
    status = api.task(key, wait=15)
    assert status["state"] == ("cancelled" if change == "cancel" else "failed")
    assert not host.marker.exists()
    result = api.benchmark_result(place, key)
    assert result["stale"] == (change == "relabel")
    assert result["done"] == len(host.calls) == 9
    assert result["optimization"]["recommendation"] is None
    levels = result["optimization"]["levels"]
    assert len(levels) == 2 and levels[0]["summary"]["paired"] == 3
    assert levels[0]["summary"]["before"]["gpu"] is None
    assert levels[1]["summary"]["paired"] == 0
    pair = api.benchmark_case(place, key, 0, 0, level=3)
    assert pair["before"]["status"] == "passed" and pair["after"] is None
    if change == "relabel":
        assert pair["prompt"] is None and pair["expected"] is None


def test_local_review_keeps_approval_and_original_measurements(host, settings, place):
    settings["optimization"].update(stream=False, gpu=False)
    key = api.run_benchmark(place, settings, api.benchmark_preview(place, settings)["stamp"], approved=True)["id"]
    assert api.task(key, wait=15)["state"] == "done"
    result = api.benchmark_result(place, key)
    assert result["optimization"]["recommendation"]
    for patch in (dict(levels=[1, 2]), dict(gpu=True), dict(maxTtftMs=100), dict(goal="other"), dict(repeats=5)):
        with pytest.raises(Problem):
            api.review_optimization(place, key, patch)
    review = api.review_optimization(place, key, dict(maxP95Ms=.000001, goal="latency"))
    assert review["recommendation"] is None
    assert api.benchmark_result(place, key) == result
    assert len(host.calls) == 28 and not host.marker.exists()
    row = api.traces(place)[0]
    api.label_trace(place, row["id"], row["revision"], "changed", "answer", "previous", "regression")
    assert api.benchmark_result(place, key)["optimization"]["recommendation"] is None
    assert api.recent_benchmarks(place)[0]["status"] == "stale"
    with pytest.raises(Problem, match="unchanged"):
        api.review_optimization(place, key, {})
