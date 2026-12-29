"""Isolated range queries, no real deployment or credentials."""

import contextlib
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from bluefold import api, benchmark_transport, computers, inference_live, platforms
from bluefold.engine import Problem
from bluefold.engine.files import write_json

INSTANCE = "PRIVATE:8000"
TARGET = {"localPort": 9090}


def matrix(*series, **extras):
    return json.dumps(dict(status="success", data={"resultType": "matrix", "result": series}, **extras))


def track(name, values, start=1000, **labels):
    return dict(metric={"__name__": name, "instance": INSTANCE, "model_name": "PRIVATE", **labels},
                values=[[start + i * 15, str(value)] for i, value in enumerate(values)])


def read(report, key):
    return next(t["points"] for t in report["analysis"]["tracks"] if t["key"] == key)


def test_import_range_supports_direct_scrape_metrics_resets_and_diagnoses():
    report = api.inference_range_import(matrix(
        track("vllm:num_requests_waiting", [999, 0, 1, 2, 3, 4, 5, 6]),
        track("vllm:num_requests_running", [0, 0, 2, 4, 6, 8, 10, 12]),
        track("vllm:num_preemptions_total", [900, 0, 15, 45, 90, 150, 225, 315]),
        track("vllm:prefix_cache_hits_total", [900, 0, 10, 15, 20, 25, 30, 30]),
        track("vllm:prefix_cache_queries_total", [900, 0, 20, 30, 40, 50, 60, 90]),
    ))
    assert report["excluded"] == 1 and report["count"] == 7
    assert read(report, "waiting")[0] == [1015000, 0]
    assert read(report, "preemptionsPerSecond")[-1] == [1105000, 6]
    assert read(report, "prefixCacheHitPct")[-1] == [1105000, 0]
    assert report["analysis"]["findings"][0]["code"] == "queue_pressure"
    assert report["analysis"]["packet"] is None
    assert "PRIVATE" not in json.dumps(report)


def test_import_range_histogram_interpolation_and_disjoint_models():
    text = matrix(
        track("vllm:time_to_first_token_seconds_bucket", [10, 20], le="0.1"),
        track("vllm:time_to_first_token_seconds_bucket", [20, 30], le="+Inf"),
        track("vllm:num_requests_waiting", [2, 3], model_name="other"),
    )
    with pytest.raises(Problem, match="model"):
        api.inference_range_import(text)
    result = api.inference_range_import(text, model="PRIVATE")
    assert read(result, "ttftP95Ms") == [[1015000, 95]]
    assert len(result["analysis"]["tracks"]) == 1


def test_no_rate_across_missing_evaluation():
    series = track("nv_inference_request_success", [10, 20, 1000, 1015, 1030])
    series["values"].pop(1)
    result = api.inference_range_import(matrix(series))
    assert result["excluded"] == 1
    assert read(result, "requestsPerSecond") == [[1045000, 1], [1060000, 1]]


@pytest.mark.parametrize("text", [
    "private invalid", '["private"]', '{"status":"error","error":"private"}',
    matrix(track("vllm:num_requests_waiting", [1]), warnings=["private"]),
    matrix(track("vllm:num_requests_waiting", ["NaN"])),
    matrix(track("vllm:num_requests_waiting", [1, 3]), track("vllm:num_requests_waiting", [1])),
    matrix(track("vllm:num_requests_waiting", [1]), track("vllm:num_requests_waiting", [2], 2000, instance="other")),
    matrix(track("vllm:num_requests_waiting", [1]), track("nv_inference_request_success", [2])),
    matrix(track("vllm:num_requests_waiting", range(121))),
    matrix(*([{}] * 513)), "é" * (2 * 1024**2 + 1),
], ids=lambda text: str(len(text)))
def test_rejects_invalid_or_mixed_ranges_without_echoing_source(text):
    with pytest.raises(Problem) as error:
        api.inference_range_import(text)
    assert "private" not in str(error.value).lower()


def test_explicit_approval_is_bound_to_endpoint_selector_model_and_time(monkeypatch):
    seen = []

    def get(url, tunnel, path, key, timeout, limit):
        assert url.hostname == "127.0.0.1" and url.port == 9090 and tunnel is key is None
        assert timeout == 8 and limit == 4 * 1024**2 and path.startswith("/api/v1/query_range?")
        params = parse_qs(urlsplit(path).query)
        seen.append(params)
        return matrix(track("nv_inference_request_success", [100, 130], int(params["start"][0])))

    monkeypatch.setattr(inference_live, "_get", get)
    preview = api.inference_range_preview(TARGET, INSTANCE)
    args = dict(target=TARGET, instance=INSTANCE, stamp=preview["stamp"], end=preview["end"], approved=True)
    for change in (dict(approved=1), dict(target={"localPort": 8080}), dict(instance="host:1234"), dict(model="other"),
                   dict(minutes=5), dict(end=preview["end"] - 1), dict(end=preview["end"] - 500)):
        with pytest.raises(Problem):
            api.inference_range(**(args | change))
    assert seen == []
    report = api.inference_range(**args)
    assert read(report, "requestsPerSecond") == [[(preview["start"] + 15) * 1000, 2]]
    assert seen[0]["query"] == [preview["query"]] and seen[0]["limit"] == ["513"]
    assert "PRIVATE" not in json.dumps(report)
    monkeypatch.setattr(inference_live, "_get", lambda *args: matrix(track("nv_inference_request_success", [10, 20], 500)))
    with pytest.raises(Problem, match="grid"):
        api.inference_range(**args)


@pytest.mark.parametrize("target,instance", [
    (TARGET, 'x"} or vector(1)'), (TARGET, ""), (TARGET, "http://host:9090/"),
    ({"localPort": True}, INSTANCE), ({"server": "profile"}, INSTANCE),
    ({"computer": "host", "port": 9090, "keyEnv": "PRIVATE"}, INSTANCE),
])
def test_forbids_custom_promql_credentials_and_non_loopback_targets(target, instance):
    with pytest.raises(Problem):
        api.inference_range_preview(target, instance)


@pytest.mark.skipif(platforms.WINDOWS, reason="Saved SSH forwarding uses private Unix sockets")
def test_saved_ssh_host_is_rechecked_before_forward(monkeypatch):
    write_json(computers.file(), {"worker": {"host": "user@lab"}})
    target = {"computer": "worker", "port": 9090}
    pre = api.inference_range_preview(target, INSTANCE)
    opened = []

    @contextlib.contextmanager
    def forward(connection):
        opened.append((connection["host"], connection["port"]))
        yield "socket", None

    def get(url, tunnel, path, key, timeout, limit):
        assert tunnel == "socket" and key is None
        return matrix(track("vllm:num_requests_waiting", [1, 2], pre["start"]))

    monkeypatch.setattr(benchmark_transport, "_forward", forward)
    monkeypatch.setattr(inference_live, "_get", get)
    assert api.inference_range(target, INSTANCE, pre["end"], pre["stamp"], approved=True)["count"] == 2
    write_json(computers.file(), {"worker": {"host": "user@different"}})
    with pytest.raises(Problem, match="changed"):
        api.inference_range(target, INSTANCE, pre["end"], pre["stamp"], approved=True)
    assert opened == [("user@lab", 9090)]
