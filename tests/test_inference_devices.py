"""Offline fixed-command checks and recorded-format NVIDIA response fixtures."""

import io
import json
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from bluefold import (
    benchmark_transport,
    computers,
    inference_devices,
    model_servers,
    platforms,
)
from bluefold.engine.files import write_json

LOCAL = dict(transport="server", address="http://127.0.0.1:8000/v1", server=None, host=None, computer=None)
A = "GPU-12345678-1234-1234-1234-123456789abc"
B = "GPU-99999999-abcd-1234-1234-123456789abc"
ROW = f"0, {A}, NVIDIA H100 80GB HBM3, 550.54.15, 1234, 81920, 77, 12, 245.30, 60, 1455, 1593\n"
ROW_B = f'1, {B}, "GPU, B", N/A, 0, 8192, 0, N/A, [Not Supported], [N/A], 0, [Not Available]\n'
KEY = "BLUEFOLD_GPU_LIVE_TEST"
POSIX = pytest.mark.skipif(platforms.WINDOWS, reason="POSIX stand-ins and saved SSH profiles")


@pytest.fixture
def query(monkeypatch):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        return SimpleNamespace(stdout=io.BytesIO((ROW + ROW_B).encode()), wait=lambda timeout: 0, returncode=0)

    monkeypatch.setenv(KEY, "private-model-token")
    monkeypatch.setenv("OTHER_SECRET", "private-unrelated-token")
    monkeypatch.setattr(subprocess, "Popen", run)
    return calls


def test_one_query_on_selected_host_with_no_inference_credentials(query):
    snapshot = inference_devices.sample(LOCAL)
    assert snapshot["note"] is None
    first, second = snapshot["devices"]
    assert first == dict(
        index="0", uuid=A, name="NVIDIA H100 80GB HBM3", driver="550.54.15",
        usedMemoryMiB=1234, totalMemoryMiB=81920, utilization=77, memoryBusy=12,
        powerWatts=245.30, temperatureC=60, smClockMHz=1455, memoryClockMHz=1593,
        smOccupancy=None, smActive=None, tensorActive=None, dramActive=None,
    )
    assert second["name"] == "GPU, B"
    assert second["utilization"] == second["usedMemoryMiB"] == second["smClockMHz"] == 0
    for field in ("memoryBusy", "temperatureC", "memoryClockMHz", "powerWatts", "driver"):
        assert second[field] is None
    (cmd, options), = query
    assert cmd == ["nvidia-smi", "--query-gpu=index,uuid,name,driver_version,memory.used,memory.total,utilization.gpu,"
                   "utilization.memory,power.draw,temperature.gpu,clocks.current.sm,clocks.current.memory",
                   "--format=csv,noheader,nounits"]
    assert " ".join(cmd) == inference_devices.QUERY
    assert not options.get("shell") and options["stdin"] == options["stderr"] == subprocess.DEVNULL
    assert options["env"]["LC_ALL"] == "C"
    assert KEY not in options["env"] and "OTHER_SECRET" not in options["env"]


def test_only_loopback_and_current_saved_server(query):
    key = model_servers.add("Local", "http://localhost:8000/v1", "private-model", KEY, {})
    target = benchmark_transport.describe(dict(server=key))
    assert inference_devices.sample(target)["devices"]
    model_servers.forget(key)
    for invalid in (target, dict(LOCAL, address="http://127.0.0.1.example.net"), dict(LOCAL, host="x"),
                    dict(LOCAL, command="private command"), None, {}):
        result = inference_devices.sample(invalid)
        assert not result["devices"] and "private" not in result["note"]
    assert len(query) == 1


@POSIX
def test_saved_ssh_revalidated_and_no_command_or_model_from_caller(query, monkeypatch):
    write_json(computers.file(), dict(worker=dict(host="user@lab")))
    target = benchmark_transport.describe(dict(computer="worker", port=8123, model="private-model", keyEnv=KEY))
    monkeypatch.delenv(KEY)
    assert inference_devices.read_devices(target)["devices"]
    for host in ("other", "-oInjected"):
        assert not inference_devices.read_devices(dict(target, host=host))["devices"]
    write_json(computers.file(), dict(worker=dict(host="other")))
    assert not inference_devices.read_devices(target)["devices"]
    (cmd, options), = query
    assert cmd[0] == "ssh" and cmd[-3:] == ["--", "user@lab", inference_devices.QUERY]
    assert {"BatchMode=yes", "StrictHostKeyChecking=yes", "UpdateHostKeys=no", "ClearAllForwardings=yes",
            "ControlMaster=no", "ForwardAgent=no", "PermitLocalCommand=no", "ForwardX11=no"} <= set(cmd)
    assert "private" not in repr(cmd) and KEY not in options["env"]


@pytest.mark.parametrize("raw", [
    b"", b"private login banner\n", b"\xff", (ROW + ROW).encode(),
    (ROW + ROW_B.replace(B, A)).encode(), (ROW + ROW_B.replace("1,", "0,")).encode(),
    ROW.replace(A, "GPU-private-token").encode(), ROW.replace("H100", "H100\x1b").encode(),
    ROW.replace("H100", "X" * 1025).encode(),
])
def test_incomplete_or_ambiguous_inventory_is_unavailable(monkeypatch, raw):
    monkeypatch.setattr(inference_devices, "_query", lambda cmd: raw)
    result = inference_devices.sample(LOCAL)
    assert not result["devices"] and result["note"] and "private" not in result["note"]


def test_invalid_numeric_fields_remain_missing(monkeypatch):
    raw = f"0, {A}, NVIDIA, secret, 200, 100, 101, -5, +Inf, NaN, 9223372036854775794, 1200".encode()
    monkeypatch.setattr(inference_devices, "_query", lambda cmd: raw)
    device, = inference_devices.sample(LOCAL)["devices"]
    assert device["memoryClockMHz"] == 1200 and device["totalMemoryMiB"] == 100
    for field in ("driver", "usedMemoryMiB", "utilization", "memoryBusy", "powerWatts", "temperatureC", "smClockMHz"):
        assert device[field] is None


@POSIX
@pytest.mark.parametrize("behavior", ["time.sleep(60)", "print('x' * 2_000_000)", "sys.exit(1)"])
def test_bounded_process_and_no_diagnostics_in_results(place, monkeypatch, behavior):
    monkeypatch.setenv("PATH", str(place))
    program = place / "nvidia-smi"
    program.write_text(f"#!{sys.executable}\nimport time, sys\nprint('private token', file=sys.stderr)\n{behavior}\n")
    program.chmod(0o700)
    monkeypatch.setattr(inference_devices, "TIMEOUT_SECONDS", .5)
    start = time.monotonic()
    result = inference_devices.read_devices(LOCAL)
    assert time.monotonic() - start < 3
    assert not result["devices"] and "private" not in result["note"]
    if behavior.startswith("time"):
        assert "timed out" in result["note"]


def test_dcgm_ratios_join_by_uuid_even_with_reordered_indices(query):
    snapshot = inference_devices.read_devices(LOCAL)
    dcgm = f"""
# TYPE DCGM_FI_PROF_SM_OCCUPANCY gauge
DCGM_FI_PROF_SM_OCCUPANCY{{gpu="1",UUID="{A}",pod="private-workload"}} 0.426731 1719654000
DCGM_FI_PROF_SM_ACTIVE{{UUID="{A}"}} .5
DCGM_FI_PROF_PIPE_TENSOR_ACTIVE{{uuid="{A.upper()}"}} 0
DCGM_FI_PROF_DRAM_ACTIVE{{gpu_uuid="{A}"}} 1
DCGM_FI_PROF_SM_OCCUPANCY_RATIO{{gpu="0",UUID="{B}"}} 3e-1
DCGM_FI_PROF_SM_UTIL_RATIO{{UUID="{B}"}} .4
DCGM_FI_PROF_TENSOR_UTIL_RATIO{{UUID="{B}"}} .1
DCGM_FI_PROF_DRAM_UTIL_RATIO{{UUID="{B}"}} .6
"""
    result = inference_devices.profile(snapshot, dcgm)
    assert result["note"] is None and "private" not in json.dumps(result)
    assert snapshot["devices"][0]["smOccupancy"] is None
    assert [[d[k] for k in ("smOccupancy", "smActive", "tensorActive", "dramActive")] for d in result["devices"]] == [
        [42.6731, 50, 0, 100], [30, 40, 10, 60],
    ]


def test_conflicts_and_mig_series_do_not_overwrite_physical_devices(query):
    result = inference_devices.sample(LOCAL, f"""
DCGM_FI_PROF_SM_OCCUPANCY{{UUID="{A}",GPU_I_PROFILE="1g.5gb",GPU_I_ID="13"}} .9
DCGM_FI_PROF_SM_OCCUPANCY{{UUID="{A}",gpu_uuid="{B}"}} .5
DCGM_FI_PROF_SM_OCCUPANCY{{UUID="{A}"}} .4
DCGM_FI_PROF_SM_ACTIVE{{UUID="{A}",pod="one"}} .3
DCGM_FI_PROF_SM_ACTIVE{{UUID="{A}",pod="two"}} .3
DCGM_FI_PROF_TENSOR_UTIL_RATIO{{UUID="{A}"}} .1
DCGM_FI_PROF_PIPE_TENSOR_ACTIVE{{UUID="{A}"}} .2
DCGM_FI_PROF_TENSOR_UTIL_RATIO{{UUID="{A}"}} .1
DCGM_FI_PROF_DRAM_ACTIVE{{gpu="0"}} .9
""")
    device = result["devices"][0]
    assert device["smOccupancy"] == 40 and device["smActive"] == 30
    assert device["tensorActive"] is device["dramActive"] is None


def test_unavailable_or_invalid_profiles_preserve_smi_without_estimating_occupancy(query):
    snapshot = inference_devices.read_devices(LOCAL)
    invalid = "\n".join(f'DCGM_FI_PROF_SM_OCCUPANCY{{UUID="{A}"}} {v}' for v in ("-1", "1.1", "73", "NaN", "Inf", "9e18"))
    for raw in ("", invalid, f'DCGM_FI_DEV_GPU_UTIL{{UUID="{A}"}} 80', "\n" * 40_001):
        result = inference_devices.profile(snapshot, raw)
        assert "DCGM" in result["note"] and result["devices"] == snapshot["devices"]


def test_exporter_with_only_tensor_and_dram_counters_explains_missing_occupancy(query):
    result = inference_devices.sample(LOCAL, f"""
DCGM_FI_PROF_TENSOR_UTIL_RATIO{{UUID="{A}"}} .9
DCGM_FI_PROF_DRAM_UTIL_RATIO{{UUID="{A}"}} .1
""")
    assert "DCGM_FI_PROF_SM_OCCUPANCY" in result["note"]
    device = result["devices"][0]
    assert device["smOccupancy"] is None and device["tensorActive"] == 90 and device["dramActive"] == 10
