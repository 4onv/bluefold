"""One read-only scheduler snapshot. No command, API address or log path comes from a job record."""

import io
import json
import re

from . import computers, platforms, trainer_console, training_metrics
from .engine import Problem
from .engine.api import call

_LIMIT = 2 * 1024 * 1024
_TAIL = 64 * 1024
_SLURM = re.compile(r"[0-9]{1,16}(?:_[0-9]{1,16})?")
_RAY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_CLOCK = re.compile(r"(?:[0-9]{1,8}-)?(?:[0-9]{1,3}:)?[0-9]{1,2}:[0-5][0-9]")
_SOURCES = ("squeue", "sacct", "ray", "slurm-log", "ray-log")
_RAY_STATES = ("PENDING", "RUNNING", "STOPPED", "SUCCEEDED", "FAILED")
_FIELDS = ("loss", "train/loss", "eval_loss", "grad_norm", "learning_rate", "epoch",
           "tokens_per_second", "samples_per_second", "step_time", "gpu/utilization_pct", "gpu/memory_gib")
_SIGNALS = {
    "GPU out of memory": r"CUDA out of memory|CUDA_ERROR_OUT_OF_MEMORY",
    "Host memory limit": r"oom[-_]kill|exceeded .{0,160}memory limit",
    "Time limit": r"DUE TO TIME LIMIT",
    "NCCL warning or error": r"NCCL (?:WARN|ERROR)|NCCL watchdog",
    "Python traceback": r"Traceback \(most recent call last\)",
}

# Isolated Python is read from stdin. No temporary files, host paths from users,
# remote working directories, redirects, credentials, or Ray runtime environments.
_SCRIPT = r"""
import http.client, json, os, signal, stat, subprocess, sys

signal.alarm(15)
source = sys.argv[1]
limit = 2 * 1024 * 1024
if source in ("squeue", "sacct"):
    args = (["squeue", "--me", "--array", "--noheader", "--format=%i|%T|%M|%l|%D"] if source == "squeue" else
            ["sacct", "--allocations", "--parsable2", "--noheader", "--user=" + str(os.getuid()),
             "--starttime=now-1day", "--format=JobID,State,Elapsed,Timelimit,NNodes,ExitCode"])
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL) as proc:
        data = proc.stdout.read(limit + 1)
        if len(data) > limit:
            proc.kill()
            sys.exit(1)
        if proc.wait():
            sys.exit(1)
        sys.stdout.buffer.write(data)
elif source == "slurm-log":
    fd = os.open(os.path.expanduser("~/slurm-" + sys.argv[2] + ".out"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
            sys.exit(1)
        f.seek(max(0, info.st_size - 65537))
        sys.stdout.buffer.write(f.read(65537))
elif source in ("ray", "ray-log"):
    api = http.client.HTTPConnection("127.0.0.1", 8265, timeout=10)
    api.request("GET", "/api/jobs" if source == "ray" else "/api/jobs/" + sys.argv[2] + "/logs")
    reply = api.getresponse()
    data = reply.read(limit + 1)
    if reply.status != 200 or len(data) > limit:
        sys.exit(1)
    result = json.loads(data)
    if source == "ray":
        fields = ("submission_id", "job_id", "status", "start_time", "end_time")
        result = [{k: item.get(k) for k in fields} for item in result]
    else:
        result = {"logs": result["logs"][-65537:]}
    print(json.dumps(result))
"""


def _fetch(source, computer, host, job):
    platforms.require_training()
    if not isinstance(computer, str) or not isinstance(host, str) or not computers.HOST.fullmatch(host):
        raise Problem("Choose a saved SSH computer.")
    if computers.known(computer)["host"] != host:
        raise Problem("The SSH destination changed. Check the computer again.")
    args = ["python3", "-I", "-S", "-", source]
    if source.endswith("-log"):
        pattern = _SLURM if source == "slurm-log" else _RAY
        if not isinstance(job, str) or not pattern.fullmatch(job):
            raise Problem("Choose a supported job ID.")
        args.append(job)
    elif job is not None:
        raise Problem("Choose a job only when reading its log.")
    try:
        # The allowlists above exclude all shell separators, path components and leading options.
        result = computers.ssh(host, " ".join(args), _SCRIPT.encode(), seconds=20)
    except Problem as exc:
        raise Problem("Could not read this snapshot. Check SSH, Python 3 and the job source, or open a local export.",
                      exc.code) from None
    if len(result) > _LIMIT:
        raise Problem("The response exceeds 2 MiB. Open a smaller export.")
    return result.decode("utf-8", errors="replace")


def _slurm(line, accounting):
    values = [v.strip() for v in line.split("|")]
    if len(values) != (6 if accounting else 5):
        raise ValueError
    job, state, elapsed, limit, nodes = values[:5]
    state = re.sub(r" by [0-9]+$", "", state)
    if (not _SLURM.fullmatch(job) or not re.fullmatch("[A-Z_]{2,32}", state) or not _CLOCK.fullmatch(elapsed)
            or not (_CLOCK.fullmatch(limit) or limit in ("UNLIMITED", "NOT_SET", "N/A", "INVALID"))
            or not re.fullmatch(r"[0-9]{1,9}", nodes)):
        raise ValueError
    code = values[5] if accounting else None
    if code and not re.fullmatch("[0-9]{1,6}:[0-9]{1,6}", code):
        raise ValueError
    return dict(id=job, status=state, elapsed=elapsed, limit=limit, nodes=int(nodes), exitCode=code, canRead=True)


def _ray(item):
    if not isinstance(item, dict):
        raise ValueError
    submission = item.get("submission_id")
    job = submission or item.get("job_id")
    if not isinstance(job, str) or not _RAY.fullmatch(job) or item.get("status") not in _RAY_STATES:
        raise ValueError
    start, end = item.get("start_time"), item.get("end_time")
    if any(t is not None and (type(t) is not int or not 0 <= t <= 8640000000000000) for t in (start, end)):
        raise ValueError
    return dict(id=job, status=item["status"], started=start, ended=end, canRead=bool(submission))


def _log(text):
    raw = text.encode()
    clipped = len(raw) > _TAIL
    if clipped:
        raw = raw[-_TAIL - 1:].partition(b"\n")[2]
    lines = raw.decode("utf-8", errors="replace").splitlines()
    reports = trainer_console.read_stream(io.BytesIO(raw))
    records = {}
    for line in lines:
        if not line.lstrip().startswith("{"):
            continue
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):
            continue
        step = item.get("step", item.get("global_step"))
        if type(step) is not int or not 0 <= step < 2**53:
            continue
        for field in _FIELDS:
            if type(value := item.get(field)) in (int, float):
                records.setdefault(field, []).append((step, value, None))
    if records:
        reports["JSONL"] = records
    series = [dict(kind=kind, metrics=training_metrics.metric_series(tags)) for kind, tags in reports.items()]
    signals = []
    for label, pattern in _SIGNALS.items():
        rx = re.compile(pattern, re.I)
        found = [i for i, line in enumerate(lines, 1) if rx.search(line)]
        if found:
            signals.append(dict(label=label, count=len(found), lastLine=found[-1]))
    return dict(clipped=clipped, lines=len(lines), signals=signals, training=series)


@call
def remote_jobs(source, computer=None, host=None, job=None, text=None, approved=False):
    """Inspect a local export or approve a single read from a saved SSH destination."""
    if source not in _SOURCES:
        raise Problem("Choose a supported scheduler or log.")
    if text is None:
        if approved is not True:
            raise Problem("Approve the SSH read first.", "needs_permission")
        text = _fetch(source, computer, host, job)
    elif computer is not None or host is not None or job is not None:
        raise Problem("Choose either an export or a saved computer.")
    try:
        if not isinstance(text, str) or len(text.encode()) > _LIMIT:
            raise Problem("Choose a UTF-8 export of at most 2 MiB.")
        if source in ("slurm-log", "ray-log"):
            return _log(json.loads(text)["logs"] if source == "ray-log" else text)
        if source == "ray":
            records = json.loads(text)
            if not isinstance(records, list):
                raise ValueError
        else:
            records = [line for line in text.splitlines() if line.strip()]
        if len(records) > 1000:
            raise Problem("Choose an export with at most 1,000 jobs.")
        rows, skipped = [], 0
        for record in records:
            try:
                rows.append(_ray(record) if source == "ray" else _slurm(record, source == "sacct"))
            except ValueError:
                skipped += 1
        if skipped and not rows:
            raise ValueError
        return dict(jobs=rows, skipped=skipped)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        raise Problem("Check the selected format and export fields.") from None
