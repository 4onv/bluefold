"""A local or SSH topology probe runs only with a bound, reviewed scope."""

import json
from copy import deepcopy

import pytest

from bluefold import (
    computers,
    gpu_hardware,
    gpu_topology,
    inference_devices,
    inference_live,
    platforms,
)
from bluefold.engine import Problem
from bluefold.engine.files import write_json

TARGET = dict(localPort=8000)
IDS = [f"GPU-{i:08x}-aaaa-4a3b-bbbb-987654321abc" for i in range(4)]
ROWS = "".join(f"{i}, {uid}, NVIDIA H100 80GB HBM3, 570.86.10, 12000, 81559, 83, 51, 390, 60, 1490, 2619\n"
               for i, uid in enumerate(IDS)).encode()
RAW = b"""
     GPU0 GPU1 GPU2 GPU3 NIC0 CPU Affinity NUMA Affinity GPU NUMA ID
GPU0 X    SYS  NV18 SYS  PIX  0-23         0              N/A
GPU1 SYS  X    SYS  NV12 PIX  24-47        1              N/A
GPU2 NV18 SYS  X    SYS  SYS  0-23         0              N/A
GPU3 SYS  NV12 SYS  X    SYS  24-47        1              N/A
NIC0 PIX  PIX  SYS  SYS  X

Legend:
  X = Self
  SYS = ...
  NV# = ...

NIC Legend:
  NIC0: private-host-data
"""


def _devices():
    return gpu_hardware.overlay(gpu_hardware.NVIDIA, dict(devices=inference_devices._parse(ROWS)), None)["devices"]


@pytest.fixture()
def commands(monkeypatch):
    calls = []

    def query(command):
        calls.append(command)
        if command == ["nvidia-smi", "topo", "-m"] or command[-1] == "nvidia-smi topo -m":
            return RAW
        assert command == inference_devices.QUERY.split() or command[-1] == inference_devices.QUERY
        return ROWS

    monkeypatch.setattr(inference_devices, "_query", query)
    monkeypatch.setattr(inference_live, "_sessions", {})
    return calls


def test_topology_is_separately_opted_in_revalidated_and_cached(commands, monkeypatch):
    for flags in (dict(topology=True), dict(gpu=True, topology=1), dict(gpu=True, topology="true")):
        with pytest.raises(Problem):
            inference_live.inference_live_preview(TARGET, **flags)
    normal = dict(gpu=True, gpuOnly=True)
    opted = dict(normal, topology=True)
    plain = inference_live.inference_live_preview(TARGET, **normal)
    scope = inference_live.inference_live_preview(TARGET, **opted)
    assert "topologyQuery" not in plain and scope["topologyQuery"] == "nvidia-smi topo -m"
    for approved, stamp, flags in ((True, plain["stamp"], opted), (False, scope["stamp"], opted), (True, scope["stamp"], normal)):
        with pytest.raises(Problem):
            inference_live.start_inference_live(TARGET, stamp, approved=approved, **flags)

    def start(options, review):
        return inference_live.start_inference_live(TARGET, review["stamp"], approved=True, **options)["id"]

    default, session = start(normal, plain), start(opted, scope)
    assert not commands
    assert "topology" not in inference_live.inference_live_sample(default)["host"]
    assert len(commands) == 1
    result = inference_live.inference_live_sample(session)
    topology = result["host"]["topology"]
    assert topology["indices"] == ["0", "1", "2", "3"] and topology["plan"] is None
    assert "private-host-data" not in json.dumps(result)
    assert topology["matrix"][0] == ["X", "SYS", "NV18", "SYS"]
    assert commands[-1] == ["nvidia-smi", "topo", "-m"]
    topology["matrix"][0][1] = "private"
    assert inference_live.inference_live_sample(session)["host"]["topology"]["matrix"][0][1] == "SYS"
    assert commands.count(["nvidia-smi", "topo", "-m"]) == 1
    monkeypatch.setattr(gpu_hardware.NVIDIA, "topology_query", "changed")
    with pytest.raises(Problem, match="changed"):
        inference_live.inference_live_sample(session)
    assert len(commands) == 4


@pytest.mark.skipif(platforms.WINDOWS, reason="Saved SSH profiles")
def test_ssh_reuses_fixed_destination_and_does_not_forward_credentials(commands):
    write_json(computers.file(), dict(worker=dict(host="user@lab")))
    target = dict(computer="worker", port=8123, model="private-model")
    options = dict(gpu=True, gpuOnly=True, topology=True)
    scope = inference_live.inference_live_preview(target, **options)
    session = inference_live.start_inference_live(target, scope["stamp"], approved=True, **options)["id"]
    assert not commands
    assert inference_live.inference_live_sample(session)["host"]["topology"]["matrix"]
    assert len(commands) == 2
    command = commands[-1]
    assert command[0] == "ssh" and command[-3:] == ["--", "user@lab", "nvidia-smi topo -m"]
    assert {"StrictHostKeyChecking=yes", "ForwardAgent=no", "ClearAllForwardings=yes"} <= set(command)
    assert "private-model" not in repr(commands)
    write_json(computers.file(), dict(worker=dict(host="other")))
    with pytest.raises(Problem, match="changed"):
        inference_live.inference_live_sample(session)
    assert len(commands) == 2


@pytest.mark.parametrize("path", ["PIX", "PXB", "PHB", "SYS", "NODE", "NV1", "NV18"])
def test_reordered_and_noncontiguous_indices_and_pci_paths(path):
    raw = f" GPU3 GPU0\nGPU0 {path} X\nGPU3 X {path}\n".encode()
    assert gpu_topology.matrix(raw, ["0", "3"]) == [["X", path], [path, "X"]]


@pytest.mark.parametrize("raw", [
    None, b"", b"\xff", RAW + b"x" * 65_536, RAW.replace(b"NV12", b"NV0"), RAW.replace(b"NV18", b"SYS", 1),
    RAW.replace(b"NV12", b"PRIVATE"), RAW.replace(b"GPU0 X", b"GPU0 PIX"),
    RAW.replace(b"GPU1 SYS", b"GPU3 SYS"), RAW.replace(b" GPU0 GPU1", b" GPU0 GPU2"),
    RAW.replace(b" GPU3 NIC0", b" GPU3 GPU4 NIC0"), RAW.replace(b"GPU3 SYS  NV12 SYS  X", b"GPU3"),
    RAW + b"GPU3 SYS NV12 SYS X\n",
])
def test_ambiguous_or_partial_topology_disables_placement(raw):
    result = gpu_topology.Monitor().sample(_devices(), dict(settings=dict(tensorParallel=4)), {}, 1000, lambda: raw)
    assert result["matrix"] is result["plan"] is None
    assert result["note"] and "PRIVATE" not in json.dumps(result)


def test_missing_topology_does_not_cancel_device_samples(commands, monkeypatch):
    def query(command):
        if command == ["nvidia-smi", "topo", "-m"]:
            raise TimeoutError("PRIVATE")
        return ROWS

    monkeypatch.setattr(inference_devices, "_query", query)
    options = dict(gpu=True, gpuOnly=True, topology=True)
    scope = inference_live.inference_live_preview(TARGET, **options)
    session = inference_live.start_inference_live(TARGET, scope["stamp"], approved=True, **options)["id"]
    host = inference_live.inference_live_sample(session)["host"]
    assert host["topology"]["matrix"] is None and host["devices"][0]["utilization"] == 83
    assert "PRIVATE" not in json.dumps(host)


def test_link_gauges_are_bytes_per_second_joined_by_uuid_and_never_inferred():
    profile = inference_devices.profile(dict(devices=_devices()), f"""
DCGM_FI_PROF_NVLINK_TX_BYTES{{gpu="0",UUID="{IDS[1]}"}} 1234000000
DCGM_FI_PROF_NVLINK_TX_BYTES{{pod="private",uuid="{IDS[1]}"}} 1234000000
DCGM_FI_PROF_NVLINK_RX_BYTES{{gpu_uuid="{IDS[1]}"}} 0
DCGM_FI_PROF_PCIE_TX_BYTES{{UUID="{IDS[1]}"}} 2.5e9
DCGM_FI_PROF_PCIE_RX_BYTES{{UUID="{IDS[1]}"}} 500000000
DCGM_FI_PROF_PCIE_TX_BYTES{{UUID="{IDS[0]}"}} 1e9
DCGM_FI_PROF_PCIE_TX_BYTES{{UUID="{IDS[0]}"}} 999999999
DCGM_FI_PROF_PCIE_RX_BYTES{{UUID="{IDS[0]}"}} 9.22e18
DCGM_FI_PROF_NVLINK_RX_BYTES{{UUID="{IDS[0]}",nvlink="2"}} 5
DCGM_FI_PROF_NVLINK_TX_BYTES{{UUID="{IDS[0]}",gpu_uuid="{IDS[1]}"}} 7
DCGM_FI_PROF_PCIE_RX_BYTES{{UUID="{IDS[2]}"}} 3
DCGM_FI_DEV_GPU_UTIL{{UUID="{IDS[2]}",GPU_I_ID="0"}} 90
DCGM_FI_PROF_NVLINK_TX_BYTES{{gpu="3"}} 10
DCGM_FI_DEV_NVLINK_BANDWIDTH_TOTAL{{UUID="{IDS[3]}"}} 4
""")
    clean = gpu_hardware.overlay(gpu_hardware.NVIDIA, profile, None)
    result = gpu_topology.Monitor().sample(clean["devices"], None, None, 0, lambda: RAW)
    assert result["traffic"][1] == dict(index="1", nvlinkTxGBs=1.234, nvlinkRxGBs=0, pcieTxGBs=2.5, pcieRxGBs=.5)
    assert all(v is None for i in (0, 2, 3) for k, v in result["traffic"][i].items() if k != "index")
    assert "private" not in json.dumps(result)


def test_resampling_drops_old_traffic_and_compute_instance_labels_disable_placement():
    first = inference_devices.profile(dict(devices=_devices()),
                                      f'DCGM_FI_PROF_PCIE_TX_BYTES{{UUID="{IDS[0]}"}} 1e9')
    assert first["devices"][0]["pcieTxGBs"] == 1
    second = gpu_hardware.overlay(gpu_hardware.NVIDIA, first,
                                  f'DCGM_FI_PROF_PCIE_TX_BYTES{{UUID="{IDS[0]}",GPU_CI_ID="0"}} 3e9')
    assert second["devices"][0]["architecture"]["status"] == "partition"
    assert "pcieTxGBs" not in second["devices"][0]


def test_plan_only_for_a_single_local_stage_of_matching_boards():
    devices = _devices()
    monitor = gpu_topology.Monitor()

    def observe(tp, pp=1):
        engine = dict(settings=dict(tensorParallel=tp, pipelineParallel=pp))
        return monitor.sample(devices[::-1], engine, {}, 1000, lambda: RAW)["plan"]

    assert observe(4)["group"] == ["0", "2"] and observe(4)["weakest"] == "NV18"
    assert observe(1)["candidate"] == 2 and observe(2)["candidate"] == 1
    assert observe(4, 2) is observe(8) is observe(None) is None
    original = deepcopy(devices[0])
    for variant in (dict(name="Other"), dict(totalMemoryMiB=None), dict(architecture=dict(status="partition")),
                    dict(architecture=dict(status="capacity"))):
        devices[0] = original | variant
        assert observe(4) is None


def test_inventory_refresh_rebinds_changed_indices_and_expires():
    monitor = gpu_topology.Monitor()
    calls = []
    devices = _devices()

    def query():
        calls.append(1)
        return RAW

    def sample(at):
        return monitor.sample(devices, None, None, at, query)

    assert sample(0)["matrix"] and sample(59_999)["matrix"] and len(calls) == 1
    assert sample(60_000)["sampledAt"] == 60_000 and len(calls) == 2
    devices[0]["index"], devices[1]["index"] = devices[1]["index"], devices[0]["index"]
    assert sample(61_000)["sampledAt"] == 61_000 and len(calls) == 3
    devices[:] = devices[:1]
    assert sample(62_000)["matrix"] is None and len(calls) == 3


@pytest.mark.parametrize("mode", ["NVLink", "PCIe", "missing", "reset", "gap", "different", "alternating", "tp1", "tiny"])
def test_change_requires_sustained_concurrent_traffic_and_timing(mode):
    monitor = gpu_topology.Monitor()
    devices = _devices()
    for i in range(6):
        field = "pcieTxGBs" if mode == "PCIe" else "nvlinkTxGBs"
        for d in devices:
            d[field] = (.002 if mode == "tiny" else 2 if i >= 3 else 1)
        if mode == "missing" and i == 4:
            devices[0][field] = None
        if mode == "alternating" and i == 4:
            devices[0][field] = 0
            devices[1][field] = 0
        engine = dict(settings=dict(tensorParallel=1 if mode == "tp1" else 4),
                      metrics=dict(tpotP95Ms=20 if i < 3 or mode == "alternating" and i == 3 else 40))
        state = dict(source="other" if mode == "different" and i == 2 else "engine", counterReset=mode == "reset" and i == 2)
        at = i * 1000 + (80_000 if mode == "gap" and i > 2 else 0)
        result = monitor.sample(devices, engine, state, at, lambda: RAW)
    if mode in ("NVLink", "PCIe"):
        assert result["trend"] == dict(link=mode, txBefore=4, txAfter=8, msBefore=20, msAfter=40)
    else:
        assert result["trend"] is None
