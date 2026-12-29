"""Opt-in host GPU observations during measured inference batches."""

import contextlib
import csv
import os
import re
import shlex
import signal
import subprocess
import threading
from urllib.parse import urlsplit

from . import benchmark_transport, computers, platforms, programs
from .engine import Problem
from .engine.files import digest

# One persistent shell per host connection. Its input consists only of empty lines.
# Querying on demand avoids buffering and leaves the GPU idle between batches.
_FIELDS = ("index,name,memory.used,memory.total,utilization.gpu,"
           "utilization.memory,power.draw,temperature.gpu")
_UUID = re.compile(r"GPU-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
_INTERVAL = .2


def reference(uuid):
    """A local comparison key for one physical GPU. Never persist the raw UUID."""
    return digest(uuid.lower()) if isinstance(uuid, str) and _UUID.fullmatch(uuid) else None


def fields(identify):
    return _FIELDS + (",clocks.current.sm,uuid" if identify else "")


def query(identify):
    return f"nvidia-smi --query-gpu={fields(identify)} --format=csv,noheader,nounits"


def location(target):
    """Never infer the host behind a public URL, DNS alias, or manual forward."""
    if not isinstance(target, dict):
        return None
    if target.get("transport") == "ssh":
        return "ssh"
    if target.get("transport") == "server" and isinstance(target.get("address"), str):
        try:
            url = urlsplit(target["address"])
        except ValueError:
            return None
        if url.scheme in ("http", "https") and re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?", url.netloc, re.I):
            return "local"
    return None


def _start(target, where, identify):
    # Re-resolve the saved target. No caller-supplied host, profile address or
    # model name can become a command or redirect an approved SSH connection.
    requested = (dict(server=target.get("server")) if where == "local" else
                 {k: target.get(k) for k in ("computer", "port", "model", "keyEnv")})
    if benchmark_transport.describe(requested) != target:
        raise Problem("The saved GPU destination changed.")
    cmd = ["/bin/sh", "-c", f"while IFS= read -r tick; do {query(identify)} || exit 1; echo; done"]
    if where == "ssh":
        cmd = ["ssh", *computers.SSH, "-S", "none", "-o", "ControlMaster=no", "-o", "ForkAfterAuthentication=no",
               "-o", "PermitLocalCommand=no", "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
               "-o", "ClearAllForwardings=yes", "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
               "--", target["host"], shlex.join(cmd)]
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "PATH", "SSH_AUTH_SOCK") if k in os.environ}
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=dict(env, LC_ALL="C"), bufsize=0, **programs.SESSION)


def _reading(raw, low, high):
    # A driver can report a subset of the requested fields on each device.
    if raw in ("N/A", "[N/A]", "[Not Supported]", "[Not Available]"):
        return None
    value = float(raw)
    if not low <= value <= high:
        raise ValueError("Invalid GPU reading")
    return value


def _sample(child, identify=False):
    child.stdin.write(b"\n")
    devices = {}
    references = set()
    for _ in range(65):
        line = child.stdout.readline(1025)
        if line == b"\n" and devices:
            return devices
        if not line.endswith(b"\n") or len(line) > 1024:
            break
        parts = next(csv.reader([line.decode()], skipinitialspace=True, strict=True))
        index, name, used, total, utilization, *extra = (part.strip() for part in parts)
        if (index in devices or not re.fullmatch("[0-9]{1,5}", index)
                or not name or not name.isprintable() or len(name) > 128 or _UUID.search(name)):
            break
        if identify:
            if len(extra) != 5 or "MIG" in name.upper().split():
                break
            device = reference(extra.pop())
            clock = _reading(extra.pop(), 0, 100_000)
            if not device or device in references:
                break
            references.add(device)
        used, total, utilization = int(used), int(total), int(utilization)
        if not (0 <= used <= total and 0 < total <= 2**30 and 0 <= utilization <= 100):
            break
        if extra:
            # Memory utilization is the fraction of time spent reading or writing device memory.
            memory, power, temperature = extra
            extra = [_reading(memory, 0, 100), _reading(power, 0, 1_000_000), _reading(temperature, -273.15, 255)]
        if identify:
            extra.extend([clock, device])
        devices[index] = (name, used, total, utilization, *extra)
    raise ValueError("No complete GPU sample")


class _Monitor:
    def __init__(self, where, enabled, identify=False):
        self.where, self.enabled = where, enabled
        self.identify = identify
        self.condition = threading.Condition()
        self.window = None
        self.closed = self.failed = False
        self.levels = {}

    @contextlib.contextmanager
    def measure(self, level):
        if not self.enabled:
            yield
            return
        with self.condition:
            self.window = (level, object())
            self.condition.notify()
        try:
            yield
        finally:
            with self.condition:
                self.window = None

    def collect(self, child):
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.closed or self.window is not None)
                    if self.closed:
                        return
                    window = self.window
                devices = _sample(child, self.identify)
                with self.condition:
                    # Discard delayed responses arriving after a batch or on the other side.
                    if not self.closed and self.window is window:
                        self.record(window[0], devices)
                    self.condition.wait_for(lambda: self.closed, _INTERVAL)
        except (OSError, ValueError, csv.Error, StopIteration):
            with self.condition:
                if not self.closed:
                    self.failed = True

    def record(self, level, devices):
        previous, readings = self.levels.get(level, (0, {}))
        if previous and (devices.keys() != readings.keys() or any(
            (row["name"], row["totalMemoryMiB"]) != (devices[i][0], devices[i][2])
            or (self.identify and row["reference"] != devices[i][-1]) for i, row in readings.items()
        )):
            raise ValueError("GPU inventory changed")
        for index, (name, used, total, utilization, *extra) in devices.items():
            row = readings.setdefault(index, dict(index=index, name=name, totalMemoryMiB=total, peakMemoryMiB=0,
                                                  meanUtilization=0, peakUtilization=0))
            if self.identify:
                row["reference"] = extra.pop()
            row["peakMemoryMiB"] = max(row["peakMemoryMiB"], used)
            row["peakUtilization"] = max(row["peakUtilization"], utilization)
            row["meanUtilization"] += (utilization - row["meanUtilization"]) / (previous + 1)
            if extra:
                keys = ("memoryBusy", "powerWatts", "temperatureC") + (("smClockMHz",) if self.identify else ())
                for key, value in zip(keys, extra, strict=True):
                    stats = row.setdefault(key, dict(count=0, mean=None, peak=None))
                    if value is not None:
                        count = stats["count"] + 1
                        mean = value if count == 1 else stats["mean"] + (value - stats["mean"]) / count
                        peak = value if count == 1 else max(value, stats["peak"])
                        row[key] = dict(count=count, mean=mean, peak=peak)
        self.levels[level] = previous + 1, readings

    def summary(self, level):
        if not self.enabled:
            return None
        with self.condition:
            samples, readings = self.levels.get(level, (0, {}))
            devices = [dict(row, samples=samples) for row in readings.values()]
            failed = self.failed
        if self.where is None:
            note = "GPU sampling requires a local endpoint or a saved SSH computer."
        elif not samples:
            note = ("GPU sampling unavailable. Check nvidia-smi and host access." if failed else
                    "No complete GPU sample during measured batches. Short requests may finish before a sample arrives.")
        else:
            note = "Host-wide readings include other processes."
            if failed:
                note += " Sampling stopped early."
        if self.where == "local":
            note += " Loopback measures this computer even if it forwards requests elsewhere."
        result = dict(samples=samples, devices=devices, note=note)
        if self.identify:
            result["identityComplete"] = samples > 0 and not failed
        return result


@contextlib.contextmanager
def monitor(target, enabled, *, identify=False):
    """Unavailable telemetry never prevents a benchmark or changes its request budget."""
    where = location(target) if enabled is True and not platforms.WINDOWS else None
    result = _Monitor(where, enabled is True, identify)
    if where is None:
        yield result
        return
    try:
        child = _start(target, where, identify)
    except (Problem, OSError, ValueError):
        result.failed = True
        yield result
        return
    worker = threading.Thread(target=result.collect, args=(child,), daemon=True)
    try:
        try:
            worker.start()
        except RuntimeError:
            result.failed = True
        yield result
    finally:
        with result.condition:
            result.closed = True
            result.condition.notify()
        with contextlib.suppress(OSError):
            child.stdin.close()
        # An unavailable device or SSH handshake must not hold up cancellation.
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                child.wait(timeout=.15)
                break
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(child.pid, sig)
        with contextlib.suppress(subprocess.TimeoutExpired):
            child.wait(timeout=.2)
        child.stdout.close()
        if worker.is_alive():
            worker.join(timeout=.2)
