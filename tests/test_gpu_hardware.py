"""Live hardware, workload and agent integration with synthetic driver and HTTP responses."""

import json
import time
from types import SimpleNamespace

import pytest

from bluefold import (
    agents,
    api,
    benchmark_gpu,
    gpu_hardware,
    inference_devices,
    inference_live,
    metric_loop,
    platforms,
)
from bluefold.engine import Problem

from .test_metric_advisor import ADVICE, body

GPU = "GPU-12345678-1234-1234-1234-123456789abc"
OTHER = GPU[:-1] + "d"
BOARD = "NVIDIA H100 80GB HBM3"
PRIVATE = "private-instance-internal"
START = 1_773_004_567


def test_offline_profiles_need_no_agent_exporter_or_driver(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Browsing published limits must not start sampling")

    monkeypatch.setattr(inference_devices, "_query", fail)
    monkeypatch.setattr(inference_live, "_get", fail)
    monkeypatch.setattr(agents, "ask", fail)
    profiles = api.gpu_architectures()
    assert all("aliases" not in p and p["sources"] for p in profiles)
    matched = gpu_hardware.describe(gpu_hardware.NVIDIA, dict(name=BOARD, totalMemoryMiB=81559))
    assert matched["status"] == "matched" and matched["profile"] in profiles
    assert matched["profile"]["memoryType"] == "HBM3" and matched["profile"]["bandwidthGBs"] == 3350
    assert gpu_hardware.describe(gpu_hardware.NVIDIA, dict(name=BOARD))["status"] == "capacity"


def _metrics(i):
    # A baseline scrape and six intervals. Waiting requests and first-token P95
    # increase in the last three intervals. Latencies are real bucket deltas.
    labels = f'model_name="{PRIVATE}",engine="0"'
    rows = [f'vllm:num_requests_waiting{{{labels}}} {1 if i <= 3 else 8}']
    for bound, count in [("0.1", min(i, 3)), ("0.3", i), ("+Inf", i)]:
        rows.append(f'vllm:time_to_first_token_seconds_bucket{{{labels},le="{bound}"}} {count * 20}')
    return "\n".join(rows)


@pytest.fixture
def watch(monkeypatch):
    state = SimpleNamespace(i=-1, name=BOARD, total=81559, uuid=GPU, driver="550.54.15",
                            duplicate=False, tp=1, pp=1, partition="", calls=[])
    now = time.monotonic()
    clock = SimpleNamespace(time=lambda: START + 2 * state.i, monotonic=lambda: now + 2 * state.i)
    monkeypatch.setattr(inference_live, "time", clock)
    monkeypatch.setattr(inference_live, "_sessions", {})

    def get(url, tunnel, path, key, timeout, limit):
        state.calls.append(path)
        assert key is None and tunnel is None
        if url.port == 9400:
            return f'DCGM_FI_PROF_SM_OCCUPANCY{{UUID="{state.uuid}",Hostname="{PRIVATE}"{state.partition}}} 0.51'
        if path == "/metrics":
            return _metrics(state.i)
        if path.startswith("/server_info"):
            config = dict(tensor_parallel_size=state.tp, pipeline_parallel_size=state.pp)
            return json.dumps(dict(vllm_config=dict(parallel_config=config), system_env=dict(hostname=PRIVATE)))
        return "{}"

    def query(command):
        assert command == inference_devices.QUERY.split()
        row = f"{state.name}, {state.driver}, 1024, {state.total}, 78, 39, 250, 62, 1600, 1593\n"
        return (f"0, {state.uuid}, {row}" + (f"1, {OTHER}, {row}" if state.duplicate else "")).encode()

    monkeypatch.setattr(inference_live, "_get", get)
    monkeypatch.setattr(inference_devices, "_query", query)
    monkeypatch.setattr(agents, "ask", lambda *args, **kw: pytest.fail("No automatic agent calls"))
    target = dict(localPort=8000)
    options = dict(gpu=True, dcgmPort=9400)
    preview = api.inference_live_preview(target, **options)
    assert preview["gpuQuery"] == inference_devices.QUERY
    state.id = api.start_inference_live(target, preview["stamp"], approved=True, **options)["id"]
    assert not state.calls

    def poll(count=1):
        for _ in range(count):
            state.i += 1
            sample = api.inference_live_sample(state.id)
        return sample

    state.poll = poll
    return state


def test_single_gpu_local_queue_diagnosis_and_frozen_approved_agent_snapshot(watch, place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    early = watch.poll(6)
    assert early["analysis"]["bottleneck"]["code"] == "unknown"
    snapshot = watch.poll()
    device, = snapshot["host"]["devices"]
    assert device["architecture"]["status"] == "matched"
    assert device["smOccupancy"] == 51 and device["totalMemoryMiB"] == 81559
    analysis = snapshot["analysis"]
    assert analysis["gpuReference"] == benchmark_gpu.reference(GPU)
    assert analysis["bottleneck"]["code"] == "queue"
    packet = analysis["packet"]
    source = dict(session=watch.id, stamp=packet["stamp"])
    assert metric_loop.current_packet(source) == packet
    screen = body(packet)["findings"][0]["gpuScreen"]
    assert screen["code"] == "queue" and screen["n"] == 6 and screen["test"] == "concurrency"
    assert screen["signals"] == [dict(key="ttftP95Ms", before=95, after=pytest.approx(290)),
                                dict(key="waiting", before=1, after=8)]
    assert screen["publishedLimits"] == dict(units=132, memoryGB=80, bandwidthGBs=3350, l2MB=50, powerW=700)
    for value in (PRIVATE, GPU, watch.id, watch.driver, "H100", "NVIDIA", str(START), "127.0.0.1",
                  analysis["gpuReference"], "nvidia.com", "http://"):
        assert value not in packet["message"]

    args = dict(source=source, stamp=packet["stamp"], preview=packet["message"], agent="chosen", approved=True)
    for bad in (dict(approved=False), dict(preview="other"), dict(stamp="other")):
        with pytest.raises(Problem):
            api.review_metric_diagnosis(**(args | bad))

    sent = []

    def respond(agent, prompt, *args, **kwargs):
        sent.append((agent, prompt))
        return dict(answer=ADVICE)

    monkeypatch.setattr(agents, "ask", respond)
    assert watch.poll()["analysis"]["packet"]["stamp"] != packet["stamp"]
    assert api.review_metric_diagnosis(**args) == ADVICE
    watch.i += 50  # The last poll is now 100 seconds old.
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(**args)
    assert caught.value.code == "not_ready" and watch.id not in inference_live._sessions
    assert sent == [("chosen", packet["message"])]


@pytest.mark.parametrize(("options", "status"), [
    (dict(total=10192), "capacity"), (dict(total="N/A"), "capacity"),
    (dict(name=BOARD + " MIG 1g.10gb"), "partition"), (dict(partition=',GPU_I_ID="0"'), "partition"),
    (dict(duplicate=True), "matched"), (dict(tp=2), "matched"), (dict(pp=2), "matched"),
])
def test_slices_mismatches_and_distributed_workloads_have_no_single_board_evidence(watch, options, status):
    vars(watch).update(options)
    snapshot = watch.poll(7)
    devices = snapshot["host"]["devices"]
    assert devices[0]["architecture"]["status"] == status
    if status != "matched":
        assert devices[0]["architecture"]["profile"] is None
    analysis = snapshot["analysis"]
    assert analysis.get("bottleneck") is None and analysis.get("gpuReference") is None
    assert "gpuScreen" not in str(analysis["packet"])


def test_unknown_board_uses_only_measured_values_without_assuming_a_profile(watch):
    watch.name = "Unrecognized " + PRIVATE
    result = watch.poll(7)
    device, = result["host"]["devices"]
    assert device["architecture"] == dict(provider="NVIDIA", status="unknown", profile=None)
    packet = result["analysis"]["packet"]
    assert PRIVATE not in packet["message"] and GPU not in packet["message"]
    screen = body(packet)["findings"][0]["gpuScreen"]
    assert screen["code"] == "queue" and screen["publishedLimits"] == {}


@pytest.mark.parametrize("changes", [
    dict(uuid=OTHER), dict(driver="580.01"), dict(name="NVIDIA H100 PCIe"), dict(total=10192),
    dict(partition=',GPU_I_PROFILE="3g.40gb"'), dict(duplicate=True),
])
def test_changed_hardware_clears_readings_and_invalidates_pending_approvals(watch, changes):
    packet = watch.poll(7)["analysis"]["packet"]
    source = dict(session=watch.id, stamp=packet["stamp"])
    assert metric_loop.current_packet(source) == packet
    vars(watch).update(changes)
    after = watch.poll()["analysis"]
    assert after["reset"] and after["packet"] is None
    assert all(len(track["points"]) == 1 for track in after["tracks"])
    assert metric_loop.current_packet(source) is None


def test_parallelism_change_on_metadata_refresh_invalidates_single_gpu_window(watch):
    packet = watch.poll(7)["analysis"]["packet"]
    watch.tp = 2
    watch.i += 25  # Past the metadata refresh interval, within the session and sample gap limits.
    snapshot = watch.poll()
    assert snapshot["engine"]["settings"]["tensorParallel"] == 2
    analysis = snapshot["analysis"]
    assert analysis["reset"] and analysis.get("gpuReference") is None
    assert metric_loop.current_packet(dict(session=watch.id, stamp=packet["stamp"])) is None


def test_failed_inventory_read_cannot_reuse_prior_board_or_approval(watch, monkeypatch):
    packet = watch.poll(7)["analysis"]["packet"]
    monkeypatch.setattr(inference_devices, "_query", lambda command: b"malformed driver response")
    snapshot = watch.poll()
    assert snapshot["host"]["devices"] == [] and snapshot["host"]["note"]
    assert snapshot["engine"]["metrics"]["waiting"] == 8
    analysis = snapshot["analysis"]
    assert analysis["reset"] and analysis.get("bottleneck") is None and analysis["device"] is None
    assert metric_loop.current_packet(dict(session=watch.id, stamp=packet["stamp"])) is None


def test_nonprofiling_partition_gauge_suppresses_only_the_matching_board(watch, monkeypatch):
    packet = watch.poll(7)["analysis"]["packet"]
    dcgm = f'DCGM_FI_DEV_GPU_UTIL{{UUID="{GPU}",GPU_I_ID="0"}} 83'
    monkeypatch.setattr(inference_live, "_exporter", lambda target, port: (dcgm, None))
    snapshot = watch.poll()
    device, = snapshot["host"]["devices"]
    assert device["architecture"]["status"] == "partition" and device["smOccupancy"] is None
    assert snapshot["analysis"]["reset"] and snapshot["analysis"].get("bottleneck") is None
    assert metric_loop.current_packet(dict(session=watch.id, stamp=packet["stamp"])) is None
    watch.uuid = OTHER
    assert watch.poll()["host"]["devices"][0]["architecture"]["status"] == "matched"


def test_python_preview_edits_cannot_replace_authorized_evidence(watch, place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    packet = watch.poll(7)["analysis"]["packet"]
    original = packet.copy()
    source = dict(session=watch.id, stamp=packet["stamp"])
    packet["message"] = "unreviewed data"
    with pytest.raises(Problem) as caught:
        api.review_metric_diagnosis(source, packet["stamp"], packet["message"], agent="chosen", approved=True)
    assert caught.value.code == "not_ready"
    metric_loop.current_packet(source).clear()
    assert metric_loop.current_packet(source) == original


def test_provider_owns_counter_names_and_device_matching(monkeypatch):
    profile = dict(id="test-v1", vendor="Example", unit="CU", aliases=["test"])

    class Example:
        name, query = "Example", "simulated inventory"

        def inventory(self, target):
            return dict(devices=[dict(name="test", uuid=GPU, partition=True)])

        def overlay(self, snapshot, exporter):
            return dict(devices=[dict(d, activeUnits=3) for d in snapshot["devices"]])

        def profiles(self):
            return [profile]

        def identify(self, device):
            return "matched", profile

    provider = Example()
    monkeypatch.setattr(gpu_hardware, "PROVIDERS", (gpu_hardware.NVIDIA, provider))
    public = api.gpu_architectures()[-1]
    assert public == dict(id="test-v1", vendor="Example", unit="CU")
    host = gpu_hardware.overlay(provider, provider.inventory({}), None)
    card, = host["devices"]
    assert card["architecture"] == dict(provider="Example", status="matched", profile=public)
    assert card["activeUnits"] == 3 and "smActive" not in card
    # A future driver cannot silently opt in to NVIDIA-specific checks.
    session = SimpleNamespace(hardware=None, history=[], previous=None)
    result = metric_loop.observe(session, dict(host=host, engine=None, at=START), None, None, "test")
    assert "bottleneck" not in result and "gpuReference" not in result
