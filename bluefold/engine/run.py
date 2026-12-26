"""Start a job, watch it, and write down how it ended. One training run at a time on this computer."""

import contextlib
import datetime
import os
import platform
import signal
import subprocess
import sys
import time
from pathlib import Path

from .. import platforms
from . import Problem, hold, job, judge, metrics, models, tools
from .files import (
    awake,
    is_locked,
    lines,
    locked,
    now,
    processes,
    read_json,
    sha,
    write,
    write_json,
)
from .hold import LOOK
from .project import ENDED, Project
from .tasks import detach


def watched(folder):
    """Is a watcher alive for this run? The lock disappears with its process."""
    return is_locked(folder / ".watcher")


def environment(folder):
    """The installed tool this job was made with, found by the job's own list of packages."""
    spec = read_json(folder / "job.json")
    tool = spec["tool"]
    if found := tools.find(tool["id"], sha(folder / "requirements.lock")):
        return found
    raise Problem(f"{tool['name']} {tool['version']}, which this run was made with, is not installed. Install it first", "not_installed")


def kill(group, wait=10):
    """Ask first, then insist. `trl` starts a second process, so always the whole group."""
    for sig in (signal.SIGTERM, signal.SIGCONT):  # a paused process cannot act on the first alone
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(group, sig)
    end = time.monotonic() + wait
    while processes(group) and time.monotonic() < end:
        time.sleep(0.2)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group, signal.SIGKILL)


def times(folder):
    """When the process really started and ended, as run.sh wrote it down. None if it did not."""
    clock = read_json(folder / "out/exit.json") or {}
    if "started" not in clock and (folder / "out/started").is_file():
        clock["started"] = int((folder / "out/started").read_text())
    return [datetime.datetime.fromtimestamp(clock[k], datetime.UTC).isoformat() if k in clock else None for k in ("started", "ended")]


def set_time_limit(project, run, minutes):
    """Also while it trains: its watcher sees the change at its next look."""
    if minutes is not None:
        minutes = job.checked({"timeLimitMinutes": minutes})["timeLimitMinutes"]
    made = project.made(run)
    if made["origin"] != "made here":
        raise Problem(f"{run} was brought in from elsewhere, so it has no time limit here", "not_supported")
    if project.folder(run).is_dir():
        refresh(project, run)
    with project.lock():
        status = read_json(project.folder(run) / "status.json") or {}
        if status.get("state") in ENDED or (project.folder(run) / ".stop").exists():
            raise Problem(f"{run} has already ended", "not_ready")
        project.add("time limit", run, minutes=minutes)


def results(project, run, code, stopped=None):
    """Judge a folder whose process has ended, from its files alone. Used here and for runs from elsewhere."""
    folder = project.folder(run)
    spec = read_json(folder / "job.json")
    started = (read_json(folder / "out/exit.json") or {}).get("started")
    if started is None and (folder / "out/started").is_file():
        started = int((folder / "out/started").read_text())
    rows = metrics.source(folder, started).new()
    write(folder / "metrics.jsonl", lines(rows))
    log = judge.training_log(folder / "log.txt")
    adapter = job.adapter_sha(folder)
    state, why, reason = judge.ended(rows, code, spec["limits"]["maxSteps"], adapter, log, stopped, spec["limits"].get("timeLimitMinutes"))
    return dict(
        state=state, endedBy=why, reason=reason, exitCode=code, step=max((r["step"] for r in rows), default=0), secondsLeft=None,
        totalSteps=spec["limits"]["maxSteps"], warnings=judge.warnings(rows), adapter=adapter, logTail=log[-15:], note=job.trained_in(folder, spec)[1], **judge.practice(rows),
    )


KEPT = ("state", "endedBy", "reason", "endedAt", "exitCode", "step", "totalSteps", "practiceLoss", "practiceLossBefore", "practiceLossAfter", "practiceLossWhy", "warnings", "adapter", "note")
LIVE = ("allowedSeconds", "watcher", "group", "groupStarted", "trainingPid", "trainingStarted", "startedClock", "startedAwake", "awakePid", "secondsLeft")


def close(project, run, status, **extra):
    """Write down how a run ended. Call with the watcher's lock held, so it happens once."""
    status = {**(read_json(project.folder(run) / "status.json") or {}), **status, **extra}
    status["endedAt"] = times(project.folder(run))[1] or now()
    for key in LIVE:
        status.pop(key, None)
    write_json(project.folder(run) / "status.json", status)
    with project.lock():
        project.add("ended", run, **{k: status.get(k) for k in KEPT})
    return status


def keep_awake(status):
    """Ask macOS not to sleep by itself while this process group trains. It ends with the training, even without us."""
    if platform.system() != "Darwin":
        return
    if any("caffeinate" in c for pid, _, c in processes(status.get("awakePid") or -1)):
        return
    with contextlib.suppress(OSError):  # man caffeinate: -i no idle sleep, -w until that process ends
        status["awakePid"] = subprocess.Popen(
            ["/usr/bin/caffeinate", "-i", "-w", str(status["group"])], start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).pid


def supervise(project, run):
    """The small process that stays with a run. It outlives the command, terminal or app that started it.

    If the watcher itself was killed, the next one picks up the training that is still going.
    """
    folder = project.folder(run)
    spec = read_json(folder / "job.json")
    limits = spec["limits"]
    stop = folder / ".stop"

    with locked(folder / ".watcher", wait=2) as mark:  # someone may be looking at this very moment
        if not mark:
            return None  # another watcher is here
        status = read_json(folder / "status.json")
        if status["state"] in ENDED:
            return status
        status["watcher"] = os.getpid()

        def set_state(state, reason, **extra):
            changed = status["state"] != state
            before = dict(status)
            status.update(state=state, reason=reason, **extra)
            if status != before:
                write_json(folder / "status.json", status)
            if changed:
                with project.lock():
                    project.add("state", run, state=state, reason=reason)

        def waiting():
            if status["reason"] == "Starting":
                loaded = (hold.holder() or {}).get("kind") == "loaded"
                set_state("waiting", "Waiting for the loaded model to leave" if loaded else "Waiting for another run to end")
            time.sleep(LOOK)
            return stop.exists()

        child = None
        if not orphan(status):
            if "group" in status:
                return settled(project, run)
            write_json(folder / "status.json", status)
            env = environment(folder)
            with hold.computer(run, waiting, kind="run", project=str(project.root), run=run, env=str(env)) as lock:
                if not lock:
                    return close(project, run, dict(status, state="stopped", endedBy="you", reason="Stopped by you before it started", warnings=[], **judge.practice([])))
                # The training process holds the lock too, so nothing else starts here even if this watcher is killed.
                child = subprocess.Popen(
                    ["bash", "run.sh", "train"], cwd=folder, start_new_session=True, pass_fds=(lock.fileno(),),
                    env=tools.clean_env(BLUEFOLD_ENV=str(env)),
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            leader = next((p[1] for p in processes(child.pid) if p[0] == child.pid), None)
            set_state("running", "Loading the model", group=child.pid, groupStarted=leader, startedAt=now(), startedClock=time.time(), startedAwake=awake())

        group = status["group"]
        if limits.get("keepAwake"):
            keep_awake(status)
            write_json(folder / "status.json", status)
        source = metrics.source(folder, status["startedClock"])
        rows, stopped, last, seen = [], None, awake(), -1
        name = tools.ADAPTERS[spec["tool"]["id"]]["marker"].format(method=spec["method"])
        minutes, read = None, None
        while True:
            if (size := project.history.stat().st_size) != read:  # it only grows, and a change of the limit is in it
                read, minutes = size, project.time_limit(run)
            done = child.poll() is not None if child else not orphan(status)
            new = source.new()
            if new and not rows:
                write(folder / "metrics.jsonl", lines(new))  # from the beginning, also after picking up
            elif new:
                with (folder / "metrics.jsonl").open("a", encoding="utf-8") as out:
                    out.write(lines(new))
            rows += new
            step = max((r["step"] for r in rows), default=-1)
            if step > seen or new:
                seen, last = step, awake()
            if done or judge.bad_step(new) is not None:
                break
            if not stop.exists() and minutes and awake() - status["startedAwake"] >= minutes * 60:
                write(stop, f"time_limit {minutes:g}")  # on disk first, so the reason survives if this process is killed
            if stopped := stop_reason(folder):
                break
            allowed = judge.patience(rows, source.checks, limits)
            quiet = awake() - last  # does not count time while the computer sleeps
            if "trainingPid" not in status:
                for pid, began, command in processes(group):
                    if name in command:
                        status.update(trainingPid=pid, trainingStarted=began)
                        break
            left = judge.seconds_left(rows, source.checks, limits["maxSteps"], limits["evalEvery"])
            info = dict(step=max(seen, 0), allowedSeconds=round(allowed, 1), warnings=judge.warnings(rows) + judge.too_long(left, awake() - status["startedAwake"], minutes), note=job.trained_in(folder, spec)[1], **judge.practice(rows, running=True))
            if quiet > allowed:
                set_state("stalled", f"No new step for {round(allowed)} seconds", secondsLeft=None, **info)
            else:
                trained = any("loss" in r for r in rows)
                reason = "Measuring the practice loss" if seen >= limits["maxSteps"] else "Training" if trained else "Loading the model" if seen < 0 else "First step"
                set_state("running", reason, secondsLeft=left, **info)
            time.sleep(LOOK)
        if not done:
            kill(group)
        code = child.wait() if child else (read_json(folder / "out/exit.json") or {}).get("exitCode")
        if processes(group):
            kill(group, 0)  # anything the tool left behind
        return close(project, run, results(project, run, code, stopped))


def stop_reason(folder):
    try:
        return (folder / ".stop").read_text() or "you"
    except FileNotFoundError:
        return None


def orphan(status):
    """Is this run's process group still there? Numbers are reused, so the start time must match as well."""
    group = status.get("group")
    if not group:
        return None
    ours = {(group, status.get("groupStarted")), (status.get("trainingPid"), status.get("trainingStarted"))}
    return group if any((pid, began) in ours for pid, began, _ in processes(group)) else None


def settled(project, run):
    """Write down how a run ended when neither its watcher nor its process is left. Call with the watcher's lock held."""
    folder = project.folder(run)
    if not (folder / "out").is_dir():
        return close(project, run, dict(state="failed", endedBy="disappeared", reason="The process disappeared before training started", warnings=[], **judge.practice([])))
    return close(project, run, results(project, run, (read_json(folder / "out/exit.json") or {}).get("exitCode"), stop_reason(folder)))


def watcher(project, run):
    """Start the detached process and wait until it has taken over."""
    folder = project.folder(run)
    detach(["bluefold.engine.run", str(project.root), run], folder / "watcher.log", lambda: watched(folder) or read_json(folder / "status.json")["state"] in ENDED)


def refresh(project, run):
    """Current status. Picks up a run whose watcher was killed, and settles one that disappeared."""
    folder = project.folder(run)
    status = read_json(folder / "status.json")
    # A Windows viewer cannot determine whether a Linux worker in WSL2 has stopped.
    if platforms.WINDOWS or status is None or status["state"] in ENDED or watched(folder):
        return status
    status = read_json(folder / "status.json")  # it may have ended just now
    if status["state"] in ENDED:
        return status
    if "group" not in status and time.time() - (folder / "status.json").stat().st_mtime < 30:
        return status  # its watcher is just starting
    if orphan(status):
        watcher(project, run)
        return read_json(folder / "status.json")
    with locked(folder / ".watcher", wait=2) as mark:  # two people can look at the same moment; one writes it down
        status = read_json(folder / "status.json")
        return settled(project, run) if mark and status["state"] not in ENDED else status


def start(project, run):
    folder = project.folder(run)
    made = project.made(run)
    if made["origin"] != "made here":
        raise Problem(f"{run} was brought in from elsewhere and cannot be started here", "not_supported")
    if (folder / "status.json").exists() or (folder / "out").exists():
        raise Problem(f"{run} was already started. Every run is kept, so make a new one", "not_ready")
    spec = job.verify(folder, made["jobSha"])
    tool = spec["tool"]["id"]
    if tools.TOOLS[tool]["label"] != tools.RUNS:
        raise Problem(f"{spec['tool']['name']} jobs are only exported, not run here. This one is set up for NVIDIA cards. Copy {folder} to such a computer and run: bash run.sh", "not_supported")
    if why := tools.can_run(tool, spec["method"]):
        raise Problem(why, "not_supported")
    if spec["device"] != "cpu" and (spec["device"] == "metal") != (platform.system() == "Darwin"):
        raise Problem(f"{run} is set up for {'the graphics chip of a Mac' if spec['device'] == 'metal' else 'an NVIDIA card'}, which this computer does not have", "not_supported")
    if spec["device"] == "cpu" and "train" in tools.ADAPTERS[tool] and platform.system() == "Darwin":
        raise Problem(f"{spec['tool']['name']} always uses the graphics chip of a Mac. Make the run without --device cpu", "not_supported")
    environment(folder)
    models.here(spec["base"]["model"], spec["base"]["revision"])
    with project.lock():
        if (folder / "status.json").exists() or (folder / "out").exists():
            raise Problem(f"{run} was already started. Every run is kept, so make a new one", "not_ready")
        write_json(folder / "status.json", dict(state="waiting", reason="Starting", step=0, totalSteps=spec["limits"]["maxSteps"]))
        project.add("state", run, state="waiting", reason="Starting")
    watcher(project, run)


def stop(project, run, wait=40):
    project.made(run)
    folder = project.folder(run)
    status = refresh(project, run)
    if status is None:
        raise Problem(f"{run} has not started", "not_ready")
    if status["state"] in ENDED:
        return status
    (folder / ".stop").touch()
    end = time.monotonic() + wait
    while watched(folder) and time.monotonic() < end:
        time.sleep(0.2)
    return refresh(project, run)


if __name__ == "__main__":
    supervise(Project(Path(sys.argv[1])), sys.argv[2])
