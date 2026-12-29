"""One read-only, host-wide NVIDIA GPU snapshot and optional DCGM profiling."""

import contextlib
import csv
import os
import re
import signal
import subprocess
import threading
import time

from . import benchmark_gpu, benchmark_transport, computers, programs
from .engine import Problem
from .inference_engine import prometheus_samples

QUERY = ("nvidia-smi --query-gpu=index,uuid,name,driver_version,memory.used,memory.total,utilization.gpu,"
         "utilization.memory,power.draw,temperature.gpu,clocks.current.sm,clocks.current.memory "
         "--format=csv,noheader,nounits")
TOPOLOGY_QUERY = "nvidia-smi topo -m"
TIMEOUT_SECONDS = 5
_MAX_OUTPUT = 64 * 1024
_UUID = re.compile(r"GPU-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
# Both exporter field names and the newer DCGM aliases are ratios in [0, 1].
# https://docs.nvidia.com/datacenter/dcgm/latest/reference/dcgm-exporter-metrics.html
_PROFILE = {
    "DCGM_FI_PROF_SM_OCCUPANCY": "smOccupancy",
    "DCGM_FI_PROF_SM_OCCUPANCY_RATIO": "smOccupancy",
    "DCGM_FI_PROF_SM_ACTIVE": "smActive",
    "DCGM_FI_PROF_SM_UTIL_RATIO": "smActive",
    "DCGM_FI_PROF_PIPE_TENSOR_ACTIVE": "tensorActive",
    "DCGM_FI_PROF_TENSOR_UTIL_RATIO": "tensorActive",
    "DCGM_FI_PROF_DRAM_ACTIVE": "dramActive",
    "DCGM_FI_PROF_DRAM_UTIL_RATIO": "dramActive",
}


# DCGM profiling reports interval rates in bytes/s, despite the BYTES suffix.
_TRAFFIC = {
    "DCGM_FI_PROF_NVLINK_TX_BYTES": "nvlinkTxGBs",
    "DCGM_FI_PROF_NVLINK_RX_BYTES": "nvlinkRxGBs",
    "DCGM_FI_PROF_PCIE_TX_BYTES": "pcieTxGBs",
    "DCGM_FI_PROF_PCIE_RX_BYTES": "pcieRxGBs",
}


def _command(target, *, topology=False):
    query = TOPOLOGY_QUERY if topology else QUERY
    where = benchmark_gpu.location(target)
    if where == "local":
        manual = dict(transport="server", address=target["address"], server=None, host=None, computer=None)
        if target == manual or benchmark_transport.describe(dict(server=target.get("server")), require_key=False) == target:
            return query.split()
    if where == "ssh":
        request = {k: target.get(k) for k in ("computer", "port", "model", "keyEnv")}
        if benchmark_transport.describe(request, require_key=False) == target:
            return ["ssh", *computers.SSH, "-S", "none", "-o", "ControlMaster=no", "-o", "ForkAfterAuthentication=no",
                    "-o", "PermitLocalCommand=no", "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
                    "-o", "ClearAllForwardings=yes", "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
                    "--", target["host"], query]
    raise Problem("Choose a local endpoint or saved SSH computer.")


def _query(command):
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "PATH", "SSH_AUTH_SOCK", "SYSTEMROOT") if k in os.environ}
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env=dict(env, LC_ALL="C"), **programs.SESSION)
    output = b""

    def collect():
        # Stop reading on overflow. A pipe also bounds bytes from a noisy remote shell.
        nonlocal output
        with contextlib.suppress(OSError), child.stdout:
            output = child.stdout.read(_MAX_OUTPUT + 1)

    reader = threading.Thread(target=collect, daemon=True)
    deadline = time.monotonic() + TIMEOUT_SECONDS
    try:
        reader.start()
        reader.join(TIMEOUT_SECONDS)
        if reader.is_alive():
            raise TimeoutError
        if len(output) > _MAX_OUTPUT or child.wait(max(0, deadline - time.monotonic())):
            raise ValueError("GPU query failed")
        return output
    finally:
        # A helper may retain the pipe after its parent exits. On timeout,
        # terminate the group before reaping the leader and releasing its PID.
        if child.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                if os.name == "nt":
                    child.kill()
                else:
                    os.killpg(child.pid, signal.SIGKILL)
            with contextlib.suppress(subprocess.TimeoutExpired):
                child.wait(.5)


def _reading(value, low, high):
    if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
        number = float(value)
        if low <= number <= high:
            return number
    return None


def _parse(raw):
    lines = raw.splitlines()
    if not 1 <= len(lines) <= 64 or any(len(line) > 1024 for line in lines):
        raise ValueError("Invalid GPU inventory")
    devices, indices, uuids = [], set(), set()
    for line in lines:
        parts = next(csv.reader([line.decode()], skipinitialspace=True, strict=True))
        index, uuid, name, driver, used, total, util, busy, power, temp, sm, memory = (s.strip() for s in parts)
        if (not re.fullmatch(r"0|[1-9][0-9]{0,4}", index) or index in indices or not _UUID.fullmatch(uuid)
                or uuid.lower() in uuids or not name.isprintable() or not 1 <= len(name) <= 128):
            raise ValueError("Invalid GPU identity")
        indices.add(index)
        uuids.add(uuid.lower())
        total = _reading(total, 1, 2**30)
        devices.append(dict(
            index=index, uuid=uuid, name=name, driver=driver if re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", driver) else None,
            usedMemoryMiB=_reading(used, 0, total or 2**30), totalMemoryMiB=total,
            utilization=_reading(util, 0, 100), memoryBusy=_reading(busy, 0, 100),
            powerWatts=_reading(power, 0, 1_000_000), temperatureC=_reading(temp, -273.15, 255),
            smClockMHz=_reading(sm, 0, 100_000), memoryClockMHz=_reading(memory, 0, 100_000),
            **dict.fromkeys(_PROFILE.values()),
        ))
    return devices


def read_devices(target):
    """Resolve saved destinations again immediately before running the fixed query."""
    try:
        return dict(devices=_parse(_query(_command(target))), note=None)
    except Problem:
        return dict(devices=[], note="Check the local endpoint or saved SSH computer and reconnect.")
    except (TimeoutError, subprocess.TimeoutExpired):
        return dict(devices=[], note="The nvidia-smi query timed out.")
    except (OSError, ValueError, csv.Error, StopIteration):
        return dict(devices=[], note="GPU readings unavailable. Check nvidia-smi and access to the selected host.")


def read_topology(target):
    """Use the same bounded, revalidated destination as the approved inventory."""
    try:
        return _query(_command(target, topology=True))
    except (Problem, OSError, ValueError, subprocess.TimeoutExpired):
        return None


def profile(snapshot, dcgm):
    """Join physical GPUs by UUID. Exporter indices can differ in containers."""
    if not snapshot["devices"] or dcgm is None:
        return snapshot
    devices = {d["uuid"].lower(): {**d, **dict.fromkeys(_PROFILE.values())} for d in snapshot["devices"]}
    for device in devices.values():
        for field in _TRAFFIC.values():
            device.pop(field, None)
    seen = {}
    try:
        for metric, labels, value in prometheus_samples(dcgm):
            ids = {v.lower() for k, v in labels.items() if k.lower() in ("uuid", "gpu_uuid")}
            if len(ids) != 1 or (uuid := ids.pop()) not in devices:
                continue
            # Even exporters without profiling enabled can report a slice on
            # ordinary device gauges. Check that before filtering for ratios.
            if any(v and k.lower().startswith(("gpu_i_", "gpu_ci_", "gpu_instance_", "compute_instance_", "mig_")) for k, v in labels.items()):
                devices[uuid]["partition"] = True
                continue
            field = _PROFILE.get(metric.upper())
            if field:
                if not 0 <= value <= 1:
                    continue
            else:
                field = _TRAFFIC.get(metric.upper())
                if (not field or not 0 <= value <= 1e15 or
                        any(k.lower() in {"nvlink", "link", "peer_gpu", "link_id"} for k in labels)):
                    continue
            # Kubernetes may repeat a GPU per workload. Conflicting gauges have no unique reading.
            key = (uuid, field)
            if seen.setdefault(key, value) != value:
                seen[key] = None
    except ValueError:
        return dict(devices=list(devices.values()), note="The DCGM metrics response is invalid or too large.")
    for (uuid, field), value in seen.items():
        if value is not None:
            if field in _TRAFFIC.values():
                if not devices[uuid].get("partition"):
                    devices[uuid][field] = value / 1e9
            else:
                devices[uuid][field] = round(100 * value, 6)
    note = None
    if not any(value is not None for value in seen.values()):
        note = "No matching DCGM profiling counters. Check GPU UUIDs and the exporter configuration."
    elif all(d["smOccupancy"] is None for d in devices.values()):
        note = "SM occupancy unavailable. Check that the DCGM exporter includes DCGM_FI_PROF_SM_OCCUPANCY."
    return dict(devices=list(devices.values()), note=note)


def sample(target, dcgm=None):
    return profile(read_devices(target), dcgm)
