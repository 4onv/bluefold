"""Offline GPU telemetry checks use short-lived stand-ins for OpenSSH and nvidia-smi."""

import io
import json
import os
import sys
import time
from types import SimpleNamespace

import pytest

from bluefold import benchmark_gpu as gpu
from bluefold import benchmark_transport, computers, model_servers, platforms
from bluefold.engine.files import write_json

KEY = "BLUEFOLD_GPU_SAMPLE_TEST"
POSIX = pytest.mark.skipif(platforms.WINDOWS, reason="Sampling requires POSIX")


def program(place, name, source):
    path = place / name
    path.write_text(f"#!{sys.executable}\nimport os, sys, time, json\nfrom pathlib import Path\n" + source)
    path.chmod(0o700)


def wait_for(ready):
    end = time.monotonic() + 4
    while not ready():
        assert time.monotonic() < end, "Sampler did not reach the expected state"
        time.sleep(.01)


@pytest.fixture
def local(place, monkeypatch):
    monkeypatch.setenv("PATH", str(place))
    monkeypatch.setenv(KEY, "private-model-token")
    monkeypatch.setenv("OTHER_SECRET", "private-unrelated-token")
    key = model_servers.add("Local", "http://127.0.0.1:8000/v1", "demo", KEY, {})
    return benchmark_transport.describe(dict(server=key))


def remote():
    write_json(computers.file(), dict(worker=dict(host="user@lab")))
    return benchmark_transport.describe(dict(computer="worker", port=8012, model="do-not-send", keyEnv=KEY))


@pytest.mark.parametrize(("address", "expected"), [
    ("http://localhost:8080/v1", "local"), ("https://[::1]/", "local"), ("http://127.0.0.1", "local"),
    ("https://127.0.0.1.example.net", None), ("https://[bad", None), ("https://example.org/v1", None),
])
def test_no_dns_or_host_inference(address, expected):
    assert gpu.location(dict(transport="server", address=address)) == expected


def test_only_explicit_opt_in_for_current_targets(local, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected subprocess")

    monkeypatch.setattr(gpu.subprocess, "Popen", unexpected)
    for enabled in (False, None, 1, "true"):
        with gpu.monitor(local, enabled) as probe, probe.measure(2):
            assert probe.summary(2) is None
    with gpu.monitor(dict(transport="server", address="https://company.invalid"), True) as probe:
        assert not probe.summary(1)["devices"]
    model_servers.forget(local["server"])
    with gpu.monitor(local, True) as probe:
        assert probe.summary(1)["samples"] == 0
    if not platforms.WINDOWS:
        ssh = remote()
        write_json(computers.file(), dict(worker=dict(host="another-host")))
        with gpu.monitor(ssh, True) as probe:
            assert probe.summary(1)["samples"] == 0
        with gpu.monitor(dict(ssh, host="-oInjected"), True) as probe:
            assert not probe.summary(1)["devices"]


@POSIX
def test_no_queries_outside_active_windows_and_independent_levels(local, place, monkeypatch):
    program(place, "nvidia-smi", """
assert "BLUEFOLD_GPU_SAMPLE_TEST" not in os.environ and "OTHER_SECRET" not in os.environ
assert sys.argv[1:] == ["--query-gpu=index,name,memory.used,memory.total,utilization.gpu,utilization.memory,power.draw,temperature.gpu",
                        "--format=csv,noheader,nounits"]
file = Path("load")
file.with_suffix(".sampled").touch()
val = int(file.read_text())
print("0, Device A, %d, 8192, %d, %d, 101.50, 49" % (val * 2, val, val + 1))
print("1, Device B, 500, 4096, 0, N/A, 0.00, [Not Supported]")
""")
    marker = place / "load.sampled"
    monkeypatch.setattr(gpu, "_INTERVAL", .16)
    with gpu.monitor(local, True) as probe:
        assert not marker.exists()
        assert not probe.summary(1)["samples"]
        for level, load in [(1, 5), (2, 30)]:
            (place / "load").write_text(str(load))
            count = probe.summary(level)["samples"]
            with probe.measure(level):
                wait_for(lambda level=level, count=count: probe.summary(level)["samples"] > count)
            assert marker.exists()
            marker.unlink()
    first = probe.summary(1)
    assert first["samples"] >= 1
    samples = first["samples"]
    assert first["devices"][0] == dict(index="0", name="Device A", samples=samples, peakMemoryMiB=10,
                                       totalMemoryMiB=8192, peakUtilization=5, meanUtilization=5,
                                       memoryBusy=dict(count=samples, mean=6, peak=6),
                                       powerWatts=dict(count=samples, mean=101.5, peak=101.5),
                                       temperatureC=dict(count=samples, mean=49, peak=49))
    assert first["devices"][1]["peakUtilization"] == 0
    assert first["devices"][1]["memoryBusy"] == first["devices"][1]["temperatureC"] == dict(count=0, mean=None, peak=None)
    assert first["devices"][1]["powerWatts"] == dict(count=samples, mean=0, peak=0)
    assert "Loopback" in first["note"] and "other processes" in first["note"]
    assert probe.summary(2)["devices"][0]["peakMemoryMiB"] == 60
    assert probe.summary(2)["devices"][0]["memoryBusy"]["mean"] == 31
    assert probe.summary(4)["devices"] == []


def test_multiple_observations_report_means_and_peaks():
    probe = gpu._Monitor("local", True)
    for memory, utilization in [(30, 5), (10, 25), (15, 15)]:
        probe.record(1, {"0": ("GPU", memory, 8192, utilization)})
    assert probe.summary(1)["devices"] == [
        dict(name="GPU", index="0", samples=3, peakMemoryMiB=30, totalMemoryMiB=8192,
             peakUtilization=25, meanUtilization=15)
    ]
    with pytest.raises(ValueError, match="inventory"):
        probe.record(1, {"0": ("Changed GPU", 1024, 4096, 10)})
    assert probe.summary(1)["samples"] == 3


def test_optional_readings_have_independent_coverage_and_valid_zeroes():
    child = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(
        b"0, GPU, 30, 8192, 10, 0, 125.25, N/A\n\n"
        b"0, GPU, 50, 8192, 20, N/A, 150.75, 26\n\n"
        b"0, GPU, 40, 8192, 30, 80, [N/A], 30\n\n"
    ))
    probe = gpu._Monitor("ssh", True)
    probe.record(1, gpu._sample(child))
    first = probe.summary(1)["devices"][0]
    for _ in range(2):
        probe.record(1, gpu._sample(child))
    row = probe.summary(1)["devices"][0]
    assert row["samples"] == 3 and row["meanUtilization"] == 20
    assert row["memoryBusy"] == dict(count=2, mean=40, peak=80)
    assert row["powerWatts"] == dict(count=2, mean=138, peak=150.75)
    assert row["temperatureC"] == dict(count=2, mean=28, peak=30)
    assert first["powerWatts"] == dict(count=1, mean=125.25, peak=125.25)
    assert first["temperatureC"] == dict(count=0, mean=None, peak=None)


@POSIX
def test_missing_ssh_is_nonfatal(local):
    with gpu.monitor(remote(), True) as probe, probe.measure(1):
        assert not probe.summary(1)["samples"]
        assert "unavailable" in probe.summary(1)["note"]


@POSIX
def test_saved_ssh_fixed_command_and_no_secret_in_environment(local, place):
    target = remote()
    program(place, "ssh", """
assert "BLUEFOLD_GPU_SAMPLE_TEST" not in os.environ and "OTHER_SECRET" not in os.environ
Path("command").write_text(json.dumps(sys.argv[1:]))
os.execv("/bin/sh", ["sh", "-c", sys.argv[-1]])
""")
    # An old five-column sample still yields the original device fields.
    program(place, "nvidia-smi", 'print("0, GPU, 0, 4096, 1")')
    with gpu.monitor(target, True) as probe, probe.measure(8):
        wait_for(lambda: probe.summary(8)["samples"])
    argv = json.loads((place / "command").read_text())
    assert argv[-3:-1] == ["--", "user@lab"]
    assert "StrictHostKeyChecking=yes" in argv and "ForwardAgent=no" in argv and "BatchMode=yes" in argv
    assert "nvidia-smi" in argv[-1] and target["model"] not in str(argv) and KEY not in str(argv)
    assert gpu.location(target) == "ssh"
    assert probe.summary(8)["devices"][0]["peakMemoryMiB"] == 0
    assert "powerWatts" not in probe.summary(8)["devices"][0]


@POSIX
def test_late_reading_cannot_leak_into_another_batch(local, place):
    program(place, "nvidia-smi", """
if not Path("started").exists():
    Path("started").touch()
    while not Path("release").exists():
        time.sleep(.01)
    print("0, Device, 1024, 2048, 90")
else:
    print("0, Device, 42, 2048, 3")
""")
    with gpu.monitor(local, True) as probe:
        with probe.measure(1):
            wait_for((place / "started").exists)
        with probe.measure(2):
            (place / "release").touch()
            wait_for(lambda: probe.summary(2)["samples"])
    assert probe.summary(1)["samples"] == 0
    assert probe.summary(2)["devices"][0]["peakMemoryMiB"] == 42


@POSIX
def test_absent_or_unavailable_gpu_is_nonfatal(local):
    with gpu.monitor(local, True) as probe, probe.measure(1):
        wait_for(lambda: probe.failed)
    stats = probe.summary(1)
    assert stats["samples"] == 0 and stats["devices"] == []
    assert "unavailable" in stats["note"]


@POSIX
def test_cancellation_reaps_stuck_ssh_process(local, place):
    program(place, "ssh", """
import signal
signal.signal(signal.SIGTERM, signal.SIG_IGN)
Path("child-pid").write_text(str(os.getpid()))
time.sleep(10)
""")
    with pytest.raises(RuntimeError, match="cancel"), gpu.monitor(remote(), True) as probe, probe.measure(1):
        wait_for((place / "child-pid").exists)
        start = time.monotonic()
        raise RuntimeError("cancel")
    assert time.monotonic() - start < 2
    with pytest.raises(ProcessLookupError):
        os.kill(int((place / "child-pid").read_text()), 0)


@pytest.mark.parametrize("data", [
    b"", b"irrelevant diagnostic\n", b"0, Device, 1, 2, N/A\n\n", b"0, Device, 1, 2, 101\n\n",
    b"0, Device, 2, 1, 30\n\n", b"0, Device, 1, 1, 30\n0, Device, 1, 1, 30\n\n",
    b"0, Device, 1, 2, 30\n", b"1" * 2000, b"\xff\n", b"1, bad\x00name, 1, 2, 4\n\n",
    b"0, Device, 1, 2, 30, 20, 40\n\n", b"0, Device, 1, 2, 30, 101, 100, 55\n\n",
    b"0, Device, 1, 2, 30, 1, -100, 55\n\n", b"0, Device, 1, 2, 30, 1, nan, 55\n\n",
    b"0, Device, 1, 2, 30, 1, 100, inf\n\n", b"0, Device, 1, 2, 30, 1, 100, 65535\n\n",
])
def test_invalid_or_partial_observations_are_never_counted(data):
    child = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(data))
    with pytest.raises(ValueError):
        gpu._sample(child)
