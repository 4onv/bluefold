"""The part that runs on your own graphics card's computer. It needs nothing but Python, and it starts nothing by itself.

python there.py start FOLDER CARD MINUTES STEP [STEP …]       run these steps of run.sh one after the other, detached
python there.py start_loop FOLDER CARD MINUTES SECONDS STEP [STEP …]  as above, with a total time budget
python there.py look FOLDER AFTER                             how it is going, and the numbers after row AFTER
python there.py stop FOLDER                                   end it
python there.py pack FOLDER                                   the results as a tar file, on standard output

FOLDER holds job/, which is the job folder, env.txt, which says where its tool is, and state.json, which only this file writes.
"""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import tarfile
import time
from pathlib import Path

LEFT_OUT = ("cache", "hf-home", "env", "prepared")


def began(pid):
    """When a process started, so a number that was given to another one is noticed."""
    done = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    return done.stdout.strip() or None


def state(folder):
    try:
        return json.loads((folder / "state.json").read_text())
    except FileNotFoundError:
        return {}


def save(folder, **values):
    part = folder / f".state.{os.getpid()}"
    part.write_text(json.dumps({**state(folder), **values}))
    os.replace(part, folder / "state.json")


def alive(s):
    return bool(s.get("pid")) and began(s["pid"]) == s.get("pidStarted") is not None


def busy(folder):
    """Another job of ours on this computer that is still going on."""
    for other in folder.parent.iterdir():
        if other != folder and alive(state(other)):
            return "another run"
    return None


def start_loop(folder, card, minutes, seconds, *steps):
    # Reconnecting must not spend a second GPU budget on the same job.
    if s := state(folder):
        if s.get("card") != card or s.get("steps") != list(steps):
            raise ValueError("The remote job changed")
        return dict(started=True)
    deadline = time.monotonic() + float(seconds) if seconds else None
    return start(folder, card, minutes, *steps, deadline=deadline)


def start(folder, card, minutes, *steps, deadline=None):
    s = state(folder)
    if alive(s) and not s["ended"] and s["steps"] == list(steps):
        return dict(started=True)
    if other := busy(folder):
        return dict(started=False, busy=other)
    (folder / "stop").unlink(missing_ok=True)
    save(folder, step=0, steps=steps, card=card, deadline=deadline, ended=False, stopped=None, codes=[], pid=None)
    child = subprocess.Popen([sys.executable, __file__, "work", str(folder), card, minutes, *steps], start_new_session=True, cwd=folder, stdin=subprocess.DEVNULL,
                             stdout=(folder / "work.txt").open("a"), stderr=subprocess.STDOUT)
    save(folder, pid=child.pid, pidStarted=began(child.pid))
    (folder / "go").touch()  # only now, so that state.json has one writer at a time
    return dict(started=True)


def work(folder, card, minutes, *steps):
    while not (folder / "go").exists():
        time.sleep(0.02)
    (folder / "go").unlink()
    home = os.environ.get("HF_HOME") or str(Path.home() / ".cache/huggingface")
    more = dict(BLUEFOLD_ENV=(folder / "env.txt").read_text().strip(), HF_HUB_OFFLINE="0", HF_TOKEN_PATH=os.environ.get("HF_TOKEN_PATH") or f"{home}/token")
    if card:
        more.update(CUDA_DEVICE_ORDER="PCI_BUS_ID", CUDA_VISIBLE_DEVICES=card)  # numbered as nvidia-smi does
    codes, stopped = [], None
    deadline = state(folder).get("deadline")
    if deadline is not None:
        limit = f"time_limit {max(0, deadline - time.monotonic()) / 60:.4f}"
    for n, step in enumerate(steps):
        if deadline is not None and time.monotonic() >= deadline:
            stopped = limit
            break
        if (folder / "stop").exists():
            stopped = "you"
            break
        save(folder, step=n)
        child = subprocess.Popen(["bash", "run.sh", *step.split()], cwd=folder / "job", start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env={**os.environ, **more})
        end = time.monotonic() + float(minutes) * 60 if minutes and step == "train" else None
        while child.poll() is None:
            if (folder / "stop").exists():
                stopped = "you"
            elif deadline is not None and time.monotonic() >= deadline:
                stopped = limit
            elif end and time.monotonic() > end:
                stopped = f"time_limit {float(minutes):g}"
            if stopped:
                end_all(child)
                break
            time.sleep(0.2)
        codes.append(child.returncode)
        if stopped or child.returncode:
            break
    save(folder, codes=codes, stopped=stopped, ended=True)


def end_all(child):
    """Ask first, then insist, and take along whatever the tool left behind."""
    for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        try:
            os.killpg(child.pid, sig)
        except (ProcessLookupError, PermissionError):  # macOS says the second when only ended processes are left
            pass
        try:
            child.wait(wait)
        except subprocess.TimeoutExpired:
            pass


def text(rows):
    """Trackio keeps its numbers as bytes, and JSON knows only text."""
    return [[x.decode() if isinstance(x, bytes) else x for x in row] for row in rows]


def numbers(folder, after):
    """New rows of Trackio's own file, as they are."""
    file = next(iter(sorted((folder / "job/out/trackio").glob("*.db"))), None)
    if not file:
        return [], []
    try:
        con = sqlite3.connect(f"{file.absolute().as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            return (text(con.execute("SELECT id, timestamp, step, metrics FROM metrics WHERE id > ? ORDER BY id LIMIT 5000", (after,))),
                    text(con.execute("SELECT id, timestamp, metrics FROM system_metrics ORDER BY id DESC LIMIT 1")))
        finally:
            con.close()
    except sqlite3.OperationalError:
        return [], []  # not made yet, or busy: the next look finds it


def look(folder, after="0"):
    going = alive(state(folder))  # first. A job that ends right now has then written how it ended before that is read
    s, out = state(folder), folder / "job/out"
    rows, system = numbers(folder, int(after))
    answered = {f.stem: f.read_bytes().count(b"\n") for f in (folder / "job/answers").glob("*.jsonl")}
    log = folder / "job/log.txt"
    tail = log.read_bytes()[-4000:].decode(errors="replace").replace("\r", "\n").split("\n")[-15:] if log.exists() else []
    begun = out / "started"
    return dict(s, alive=going, begun=int(begun.read_text() or 0) if begun.exists() else None, now=time.time(), rows=rows, system=system, answered=answered, log=[x for x in tail if x.strip()])


def stop(folder):
    (folder / "stop").touch()
    end = time.monotonic() + 30
    while alive(state(folder)) and not state(folder).get("ended") and time.monotonic() < end:
        time.sleep(0.2)
    return look(folder)


def pack(folder):
    def keep(info):
        parts = Path(info.name).parts
        return None if info.issym() or info.islnk() or len(parts) > 1 and (parts[1] in LEFT_OUT or len(parts) > 2 and parts[1] == "out" and (parts[2] in LEFT_OUT or parts[2].startswith("checkpoint-"))) else info

    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        tar.add(folder / "job", "job", filter=keep)


if __name__ == "__main__":
    name, where, *rest = sys.argv[1:]
    found = dict(start=start, start_loop=start_loop, work=work, look=look, stop=stop, pack=pack)[name](Path(where).expanduser().absolute(), *rest)
    if found is not None:
        print(json.dumps(found))
