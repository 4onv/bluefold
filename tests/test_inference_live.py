"""Exercise monitoring on isolated HTTP servers, with no model, key, SSH host or GPU required."""

import contextlib
import http.client
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from bluefold import (
    benchmark_transport,
    computers,
    inference_devices,
    model_servers,
    platforms,
)
from bluefold import inference_live as live
from bluefold.engine import Problem
from bluefold.engine.files import write_json

ENV = "BLUEFOLD_GPU_LIVE"
TOKEN = "never-display-this-key"
PRIVATE = "private-details-from-endpoint"
UUID = "GPU-12345678-1234-1234-1234-123456789abc"
ROW = f"0, {UUID}, NVIDIA H100, 550.54.15, 1234, 81920, 77, 12, 245.30, 60, 1455, 1593\n".encode()
METRICS = f'vllm:prompt_tokens_total{{model_name="lab/model",pod="{PRIVATE}"}} 123\n'
PROFILE = f'DCGM_FI_PROF_SM_OCCUPANCY{{gpu="0",UUID="{UUID}",Hostname="{PRIVATE}"}} 0.57\n'
PATHS = ["/metrics", "/version", "/server_info?config_format=json", "/get_server_info", "/v1/models"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.calls.append((self.path, self.headers.get("Authorization")))
        code, reply = self.server.replies.get(self.path, (404, PRIVATE))
        if code is None:
            self.close_connection = True
            return
        if callable(reply):
            reply = reply()
        if isinstance(reply, dict):
            reply = json.dumps(reply)
        body = reply.encode() if isinstance(reply, str) else reply
        self.send_response(code)
        if code == 307:
            self.send_header("Location", "/private")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(live, "_sessions", {})
    monkeypatch.setenv(ENV, TOKEN)
    monkeypatch.setattr(inference_devices, "_query", lambda cmd: ROW)


@pytest.fixture
def server():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as s:
        s.calls = []
        s.replies = {
            "/lab/metrics": (200, METRICS),
            "/lab/version": (200, {"version": "0.9.1", "secret": PRIVATE}),
            "/lab/get_server_info": (200, {"framework": "vllm", "secret": PRIVATE}),
            "/lab/v1/models": (200, {"data": [{"id": "lab/model", "max_model_len": 8192, "root": PRIVATE}]}),
            "/metrics": (200, PROFILE),
        }
        s.address = f"http://127.0.0.1:{s.server_port}/lab/v1"
        s.target = dict(server=model_servers.add("Lab", s.address, "lab/model", ENV, {}))
        thread = threading.Thread(target=s.serve_forever, args=(.01,), daemon=True)
        thread.start()
        try:
            yield s
        finally:
            s.shutdown()
            thread.join(2)


def start(target, **flags):
    scope = live.inference_live_preview(target, **flags)
    return live.start_inference_live(target, scope["stamp"], approved=True, **flags)["id"]


def safe(data):
    assert PRIVATE not in json.dumps(data) and TOKEN not in json.dumps(data)


@pytest.mark.parametrize("use_key", [True, False])
def test_passive_review_then_one_read_per_poll_and_no_key_to_dcgm(server, monkeypatch, use_key):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    options = live.inference_live_options()
    assert options["servers"][0]["local"]
    flags = dict(gpu=True, useKey=use_key, dcgmPort=server.server_port)
    scope = live.inference_live_preview(server.target, **flags)
    assert scope["paths"] == ["/lab" + path for path in PATHS]
    assert scope["keyEnv"] == (ENV if use_key else None)
    assert scope["gpuQuery"] == inference_devices.QUERY and scope["location"] == "local"
    session = start(server.target, **flags)
    assert not server.calls
    first = live.inference_live_sample(session)
    auth = f"Bearer {TOKEN}" if use_key else None
    assert sorted(server.calls) == sorted([(p, auth) for p in scope["paths"]] + [("/metrics", None)])
    engine = first["engine"]
    assert engine["framework"] == "vLLM" and engine["version"] == "0.9.1"
    assert engine["settings"]["maxModelLen"] == 8192
    assert engine["metrics"]["inputTokens"] == 123 and engine["metrics"]["inputTokensPerSecond"] is None
    assert "state" not in engine and first["at"] > 0
    assert first["host"]["devices"][0]["smOccupancy"] == 57
    server.calls.clear()
    server.replies["/lab/metrics"] = (200, METRICS.replace("123", "456"))
    second = live.inference_live_sample(session)
    assert sorted(server.calls) == [("/lab/metrics", auth), ("/metrics", None)]
    assert second["engine"]["version"] == "0.9.1" and second["engine"]["settings"]["maxModelLen"] == 8192
    assert second["engine"]["metrics"]["inputTokensPerSecond"] > 0
    safe([options, scope, first, second])


def test_missing_saved_key_only_blocks_authenticated_requests(server, monkeypatch):
    authenticated = start(server.target, useKey=True)
    monkeypatch.delenv(ENV)
    with pytest.raises(Problem, match=ENV):
        live.inference_live_preview(server.target, useKey=True)
    with pytest.raises(Problem, match=ENV):
        live.inference_live_sample(authenticated)
    assert not server.calls
    data = live.inference_live_sample(start(server.target, gpu=True))
    assert data["host"]["devices"][0]["utilization"] == 77
    assert data["engine"]["framework"] == "vLLM"
    assert all(auth is None for _, auth in server.calls)


def test_start_requires_explicit_approval_matching_preview_and_unchanged_profile(server, place):
    stamp = live.inference_live_preview(server.target)["stamp"]
    for approval in (False, 1, "true"):
        with pytest.raises(Problem):
            live.start_inference_live(server.target, stamp, approved=approval)
    for flags in (dict(gpu=True), dict(useKey=True), dict(gpu=True, dcgmPort=9400)):
        with pytest.raises(Problem):
            live.start_inference_live(server.target, stamp, approved=True, **flags)
    with pytest.raises(Problem):
        live.start_inference_live(dict(localPort=server.server_port), stamp, approved=True)
    session = start(server.target)
    profiles = model_servers.profiles()
    profiles[server.target["server"]]["address"] = server.address.replace("/lab/", "/changed/")
    write_json(place / "home/model-servers.json", profiles)
    with pytest.raises(Problem, match="changed"):
        live.inference_live_sample(session)
    assert not server.calls


@pytest.mark.parametrize("target", [
    None, {}, {"localPort": 0}, {"localPort": 65536}, {"localPort": True}, {"localPort": "80"},
    {"localPort": 80, "host": "unreviewed"}, {"computer": "unknown", "port": 80},
])
def test_invalid_or_expanded_targets_rejected(target):
    with pytest.raises(Problem):
        live.inference_live_preview(target)


def test_only_host_bound_gpu_sources_and_explicit_options():
    external = dict(server=model_servers.add("Lab", "https://example.invalid/v1", "demo", None, {}))
    assert live.inference_live_preview(external)["location"] is None
    with pytest.raises(Problem):
        live.inference_live_preview(external, gpu=True)
    for flags in (dict(gpu=1), dict(gpuOnly=True), dict(useKey=True), dict(dcgmPort=9400),
                  dict(gpu=True, dcgmPort=True), dict(gpu=True, dcgmPort=0), dict(gpu=True, dcgmPort=65536)):
        with pytest.raises(Problem):
            live.inference_live_preview(dict(localPort=8000), **flags)


def test_gpu_only_skips_engine_and_survives_unavailable_exporter(server, monkeypatch):
    flags = dict(gpu=True, gpuOnly=True, dcgmPort=server.server_port)
    target = dict(localPort=server.server_port)
    preview = live.inference_live_preview(target, **flags)
    assert preview["paths"] == [] and preview["address"] is preview["keyEnv"] is None
    with pytest.raises(Problem):
        live.inference_live_preview(server.target, useKey=True, **flags)
    session = start(target, **flags)
    first = live.inference_live_sample(session)
    assert first["engine"] is None and first["host"]["devices"][0]["smOccupancy"] == 57
    monkeypatch.setattr(live, "_MAX_BYTES", 64)
    for response in ((503, PRIVATE), (200, PROFILE)):
        server.replies["/metrics"] = response
        data = live.inference_live_sample(session)
        device = data["host"]["devices"][0]
        assert device["smOccupancy"] is None and device["utilization"] == 77
        assert data["engine"] is None and "DCGM" in str(data["notes"])
        safe(data)
    assert server.calls == [("/metrics", None)] * 3


@pytest.mark.parametrize(("code", "body", "error"), [
    (307, PRIVATE, "307"), (401, TOKEN, "401"), (500, PRIVATE, "500"),
    (None, "", "unreachable"),
    (200, METRICS + TOKEN, "unsafe"), (200, METRICS * 128, "oversized"), (200, b"\xff", "invalid"),
])
def test_failed_read_does_not_follow_redirect_or_leak_error_or_bridge_gap(server, monkeypatch, code, body, error):
    monkeypatch.setattr(live, "_MAX_BYTES", 512)
    session = start(server.target, useKey=True)
    live.inference_live_sample(session)
    server.calls.clear()
    server.replies["/lab/metrics"] = (code, body)
    failed = live.inference_live_sample(session)
    assert error in str(failed["engine"]["notes"])
    assert failed["engine"]["metrics"]["inputTokens"] is None and failed["host"] is None
    assert server.calls == [("/lab/metrics", f"Bearer {TOKEN}")]
    safe(failed)
    server.replies["/lab/metrics"] = (200, METRICS.replace("123", "456"))
    assert live.inference_live_sample(session)["engine"]["metrics"]["inputTokensPerSecond"] is None


def test_missing_gpu_keeps_engine_live_and_skips_redundant_metadata_fallback(server, monkeypatch):
    def unavailable(command):
        raise FileNotFoundError(PRIVATE)

    monkeypatch.setattr(inference_devices, "_query", unavailable)
    server.replies["/lab/server_info?config_format=json"] = (200, {"framework": "vllm", "secret": PRIVATE})
    data = live.inference_live_sample(start(server.target, gpu=True))
    assert not data["host"]["devices"] and "nvidia-smi" in data["host"]["note"]
    assert data["engine"]["metrics"]["inputTokens"] == 123
    assert ("/lab/get_server_info", None) not in server.calls
    safe(data)


def test_stop_during_request_discards_reading_and_disallows_overlapping_samples(server):
    entered, resume = threading.Event(), threading.Event()

    def delayed():
        entered.set()
        resume.wait(3)
        return METRICS

    server.replies["/metrics"] = (200, delayed)
    session = start(dict(localPort=server.server_port))
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(live.inference_live_sample, session)
        try:
            assert entered.wait(2)
            with pytest.raises(Problem) as caught:
                live.inference_live_sample(session)
            assert caught.value.code == "busy"
            assert live.stop_inference_live(session)["stopped"]
        finally:
            resume.set()
        with pytest.raises(Problem, match="stopped"):
            first.result(timeout=3)
    with pytest.raises(Problem, match="stopped"):
        live.inference_live_sample(session)
    assert server.calls == [("/metrics", None)]


def test_idle_expiry_and_session_limit_require_fresh_start(server):
    sessions = [start(server.target) for _ in range(8)]
    with pytest.raises(Problem) as caught:
        start(server.target)
    assert caught.value.code == "busy"
    live._sessions[sessions[0]].touched -= live._IDLE + 1
    with pytest.raises(Problem, match="expired"):
        live.inference_live_sample(sessions[0])
    assert start(server.target) not in sessions
    assert not server.calls


@pytest.mark.skipif(platforms.WINDOWS, reason="Saved SSH forwarding uses private Unix sockets")
def test_ssh_forwards_only_approved_ports_and_rechecks_host(server, monkeypatch):
    write_json(computers.file(), dict(worker=dict(host="user@lab")))
    opened, closed, requests = [], [], []
    target = dict(computer="worker", port=8123, keyEnv=ENV)

    @contextlib.contextmanager
    def forward(resolved):
        opened.append((resolved["host"], resolved["port"]))
        try:
            yield "mock-socket", None
        finally:
            closed.append(resolved["port"])

    def connect(path, port, timeout):
        requests.append((path, port))
        return http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=timeout)

    monkeypatch.setattr(benchmark_transport, "_forward", forward)
    monkeypatch.setattr(benchmark_transport, "_Forwarded", connect)
    server.replies["/metrics"] = (200, METRICS + PROFILE)
    session = start(target, gpu=True, dcgmPort=9400, useKey=True)
    data = live.inference_live_sample(session)
    assert data["engine"]["framework"] == "vLLM" and data["host"]["devices"][0]["smOccupancy"] == 57
    assert sorted(opened) == [("user@lab", 8123), ("user@lab", 9400)] and sorted(closed) == [8123, 9400]
    assert sorted(requests) == [("mock-socket", 8123)] * len(PATHS) + [("mock-socket", 9400)]
    assert ("/metrics", None) in server.calls and ("/metrics", f"Bearer {TOKEN}") in server.calls
    safe(data)
    write_json(computers.file(), dict(worker=dict(host="another-host")))
    with pytest.raises(Problem, match="changed"):
        live.inference_live_sample(session)
    assert len(opened) == 2


def test_new_model_and_process_cannot_inherit_old_config_or_speed(server):
    target = dict(localPort=server.server_port)
    server.replies["/metrics"] = (200, METRICS + "process_start_time_seconds 100\n")
    server.replies["/version"] = (200, {"version": "0.9.1"})
    server.replies["/server_info?config_format=json"] = (200, {"vllm_config": {"model_config": {"dtype": "float16"}}})
    session = start(target)
    first = live.inference_live_sample(session)["engine"]
    assert first["settings"]["dtype"] == "float16"
    server.replies["/metrics"] = (200, METRICS.replace("123", "555") + "process_start_time_seconds 200\n")
    server.replies["/version"] = (200, {"version": "0.10.0"})
    server.replies["/server_info?config_format=json"] = (200, {"vllm_config": {"model_config": {"dtype": "bfloat16"}}})
    changed = live.inference_live_sample(session)["engine"]
    assert not changed["settings"] and changed["version"] is None and changed["metrics"]["inputTokensPerSecond"] is None
    refreshed = live.inference_live_sample(session)["engine"]
    assert refreshed["version"] == "0.10.0" and refreshed["settings"]["dtype"] == "bfloat16"
    server.replies["/metrics"] = (200, METRICS.replace("lab/model", "other") + "process_start_time_seconds 200\n")
    swapped = live.inference_live_sample(session)["engine"]
    assert not swapped["settings"] and swapped["version"] is None and swapped["metrics"]["inputTokensPerSecond"] is None


def test_failed_discovery_does_not_hammer_metadata(server):
    server.replies["/metrics"] = (503, PRIVATE)
    session = start(dict(localPort=server.server_port))
    live.inference_live_sample(session)
    server.calls.clear()
    live.inference_live_sample(session)
    assert server.calls == [("/metrics", None)]
