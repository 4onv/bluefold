"""Your own graphics card, on another computer you can reach with SSH.

Bluefold uses the `ssh` on this computer with your own settings and keys, and never asks for a password. On the other
computer everything is in ~/.bluefold: the tools, installed once with the same locked packages as here, and one folder per run.
A run goes on there when this computer sleeps or the connection breaks, and Bluefold picks it up again.

Copied there: the job folder, with the training rows and the practice questions. Test questions only after their release.
The base model is downloaded there from Hugging Face, with the login that computer has, if any.
"""

import contextlib
import datetime
import io
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

from . import programs
from .engine import Problem, answers, data, job, judge, metrics, models, tasks, tools
from .engine.files import (
    digest,
    home,
    human,
    lines,
    locked,
    now,
    read_json,
    sha,
    write,
    write_json,
)
from .engine.importer import import_job
from .engine.project import Project

tasks.WORK["away"] = __name__
LOOK = float(os.environ.get("BLUEFOLD_LOOK") or 4)  # seconds between two looks
PATIENCE = 15 * LOOK  # and between two tries without a connection
ROWS = 5000  # numbers in one answer of there.py
SSH = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4", "-T")
HOST = re.compile(r"[A-Za-z0-9_\[:][\w.@:%\[\]-]*")
HELPER = Path(__file__).with_name("there.py")
UV = "https://docs.astral.sh/uv/getting-started/installation/"

PROBE = r"""
echo "system=$(uname -s) $(uname -m)"
for f in "$(command -v uv)" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do [ -x "$f" ] && echo "uv=$f" && break; done
echo "free=$(df -Pk "$HOME" | awk 'NR==2 {print $4}')"
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=index,name,memory.total,memory.used,driver_version --format=csv,noheader,nounits | sed 's/^/card=/'
for f in "$HOME"/.bluefold/tools/*/.ready; do [ -e "$f" ] && echo "tool=$(basename "$(dirname "$f")")"; done
echo "home=$HOME"
"""


class Unreachable(Problem):
    pass


def ssh(host, command, given=None, out=None, seconds=120):
    """Run one command there. Returns what it printed, or raises Problem in plain words."""
    try:
        code, printed, errors = programs.run(["ssh", *SSH, "--", host, command], given or b"", out, seconds)
    except FileNotFoundError:
        raise Problem("The ssh command is missing on this computer", "not_installed") from None
    if code is None:
        raise Unreachable(f"{host} did not answer in time", "no_internet")
    said = errors.decode(errors="replace").strip()
    if code == 255:  # man ssh: 255 is an error of ssh itself
        last = said.splitlines()[-1] if said else "no reason given"
        if "Host key verification failed" in said or "authenticity of host" in said:
            raise Problem(f"This computer has not met {host} yet. Connect once in a terminal and check its fingerprint: ssh {host}", "needs_permission", detail=said[-1500:])
        if "Permission denied" in said:
            raise Problem(f"{host} did not let you in. Bluefold uses your SSH key and never asks for a password. This has to work first: ssh {host}", "needs_permission", detail=said[-1500:])
        raise Unreachable(f"{host} could not be reached: {last[:200]}", "no_internet", detail=said[-1500:])
    if code:
        raise Problem(f"A command on {host} ended with exit code {code}", "tool_failed", detail=said[-1500:])
    return printed if out is None else None


# The list of computers


def file():
    return home() / "computers.json"


def every():
    return read_json(file(), {}) or {}


def known(name):
    found = every().get(name)
    if not found:
        raise Problem(f"No computer called {name}. Add it first", "not_found")
    return found


def add(name, host):
    """Connect once, look at what is there, and keep the address. Nothing is installed."""
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,40}", name or ""):
        raise Problem("Give it a short name of letters, digits, dots and dashes")
    if not HOST.fullmatch(host or ""):
        raise Problem("The address must be like user@computer, or a name from your SSH settings")
    found = probe(host)
    with locked(home() / ".computers.lock"):
        write_json(file(), {**every(), name: dict(host=host, addedAt=now(), **found)})
    return dict(name=name, **known(name))


def look(name):
    """What is there now: the cards, free space, and whether tools can be installed."""
    host = known(name)["host"]
    found = probe(host)
    with locked(home() / ".computers.lock"):
        write_json(file(), {**every(), name: {**known(name), **found}})
    return dict(name=name, **known(name))


def forget(name):
    """Only this computer forgets it. Nothing there is changed."""
    known(name)
    if using := [t for t in tasks.listing("away") if t["state"] not in tasks.ENDED and t["about"]["computer"] == name]:
        raise Problem(f"{using[0]['about']['run']} is still going on there", "busy")
    with locked(home() / ".computers.lock"):
        write_json(file(), {k: v for k, v in every().items() if k != name})
    return dict(name=name, removed=True)


def listing():
    return [dict(name=k, **v) for k, v in every().items()]


def probe(host):
    text = ssh(host, "sh -s", PROBE.encode(), seconds=60).decode(errors="replace")
    pairs = [line.split("=", 1) for line in text.splitlines() if "=" in line]
    one = dict(pairs)
    cards = []
    for value in (v for k, v in pairs if k == "card"):
        part = [x.strip() for x in value.split(",")]
        if len(part) == 5 and part[2].isdigit():
            cards.append(dict(index=part[0], name=part[1], memory=int(part[2]), used=int(part[3] or 0), driver=part[4]))
    system = one.get("system", "unknown")
    trouble = None
    if system.split()[0] not in ("Linux", "Darwin"):
        trouble = f"Bluefold needs Linux there, and this is {system}"
    elif not one.get("uv"):
        trouble = "uv is missing there. Install it on that computer first, then look again"
    return dict(system=system, cards=cards, uv=one.get("uv"), free=int(one.get("free") or 0) * 1024, tools=[v for k, v in pairs if k == "tool"], home=one.get("home"), trouble=trouble,
                link=UV if trouble and "uv" in trouble else None, seenAt=now())


def device(name):
    computer = known(name)
    return "cuda" if computer["cards"] else "metal" if computer["system"] == "Darwin arm64" else "cpu"


# One run there, as a task here. The task can end and start again at any point.


def id_of(project, run):
    return f"away-{digest(str(project.root.resolve()))[:8]}-{run}"


def sent(project):
    """{run: the computer it was sent to last}"""
    return {e["run"]: e["to"] for e in project.events() if e["event"] == "sent"}


def where(project, run):
    return sent(project).get(run)


def going(project, run):
    """The task that looks after a run there, or None when nothing is going on. Picks it up again if its process was lost."""
    id = id_of(project, run)
    if not (tasks.place(id) / "status.json").is_file():
        return None
    task = tasks.view(id)
    if task["state"] == "failed" and task["code"] == "interrupted":
        about = task["about"]
        return begin(project, run, about["computer"], about["steps"])
    return task if task["state"] not in tasks.ENDED else None


def begin(project, run, name, steps):
    return tasks.begin("away", dict(project=str(project.root.resolve()), run=run, computer=name, steps=steps), dict(root=str(project.root), run=run, name=name, steps=steps), id=id_of(project, run))


def start(project, run, name):
    computer = known(name)
    folder, made = project.folder(run), project.made(run)
    if made["origin"] != "made here":
        raise Problem(f"{run} was brought in from elsewhere and cannot be started", "not_supported")
    if (folder / "status.json").exists() or (folder / "out").exists():
        raise Problem(f"{run} was already started. Every run is kept, so make a new one", "not_ready")
    if going(project, run):
        raise Problem(f"{run} is already going on", "not_ready")
    spec = job.verify(folder, made["jobSha"])
    if spec["tool"]["id"] == "mlx-lm":
        raise Problem("MLX-LM jobs only run on this computer. Make this run with another tool", "not_supported")
    if spec["device"] == "metal" and computer["system"] != "Darwin arm64":
        raise Problem(f"{run} is set up for the graphics chip of a Mac, and {name} is not one. Make the run for {name}", "not_supported")
    if spec["device"] == "cuda" and not computer["cards"]:
        raise Problem(f"{name} has no NVIDIA card that Bluefold can see", "not_supported")
    if computer["trouble"]:
        raise Problem(computer["trouble"], "not_installed", link=computer["link"])
    base = spec["base"]
    if f"{base['model']}@{base['revision']}" in models.added():
        raise Problem(f"{base['model']} is only on this computer, and Bluefold does not copy models. Use one that is on Hugging Face", "not_supported")
    with project.lock():
        project.add("sent", run, to=name)
    return begin(project, run, name, ["train", "answer practice", "answer practice --base"])


def answer_test(project, run):
    """The released test questions, answered where the run was trained: before and after training."""
    name = where(project, run)
    if project.used().get(project.test(run)[0].key) != run:
        raise Problem(f"The test questions have not been released to {run}", "test_questions")
    return begin(project, run, name, ["answer test --base", "answer test"])


def exports(tool):
    """Whether Bluefold only writes the jobs of this tool here, and trains them on another computer."""
    return tools.TOOLS.get(tool, {}).get("label") == tools.EXPORTS


def shown(project, rows):
    """The rows of runs with their computer. A run that is going on there shows what is known from there."""
    there = sent(project)
    rows = [{**row, "exported": exports(row["tool"]), "computer": there.get(row["run"])} for row in rows]
    return [live(project, row["run"], row) if row["computer"] else row for row in rows]


def live(project, run, row):
    task = going(project, run)
    place = tasks.place(id_of(project, run))
    if task and "train" in task["about"]["steps"]:
        return {**row, "state": "waiting", "reason": task["reason"], **(read_json(place / "live.json") or {})}
    if row["state"] == "ready" and (place / "status.json").is_file():
        last = tasks.view(id_of(project, run))
        row["reason"] = f"Not started on {row['computer']}: {last['reason']}"
    return row


def numbers(project, run):
    file = tasks.place(id_of(project, run)) / "metrics.jsonl"
    return [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines()] if file.is_file() else []


def stop(project, run):
    """End it there. The task here then brings back what there is."""
    task = going(project, run)
    if not task:
        raise Problem(f"{run} is not going on", "not_ready")
    if not (tasks.place(task["id"]) / "live.json").is_file():
        return tasks.cancel(task["id"])  # nothing was started there yet
    there(known(task["about"]["computer"]), folder_there(project, run), "stop")
    return tasks.wait_for(task["id"], 60)


def folder_there(project, run):
    return f"~/.bluefold/jobs/{project.made(run)['jobId']}"


def there(computer, folder, what, *more, out=None, seconds=120):
    """Call there.py, which was copied next to the job, with the tool's own Python."""
    words = " ".join(shlex.quote(str(x)) for x in more)
    text = ssh(computer["host"], f'"$(cat {tilde(folder)}/env.txt)/bin/python" {tilde(folder)}/there.py {what} {tilde(folder)} {words}', out=out, seconds=seconds)
    return json.loads(text.decode().strip().splitlines()[-1]) if out is None else None  # a login script may print something first


def tilde(path):
    """Our own folders there begin with ~, which a shell only replaces outside quotes."""
    return "~/" + shlex.quote(path[2:])


def has(computer, path):
    return ssh(computer["host"], f"[ -e {tilde(path)} ] && echo yes || echo no").split()[-1:] == [b"yes"]


def install(task, name, computer, folder):
    """The same locked packages as here, once per version. uv keeps what it downloaded, so a second try carries on."""
    spec = read_json(folder / "job.json")
    info = tools.TOOLS[spec["tool"]["id"]]
    place = f"~/.bluefold/tools/{spec['tool']['id']}-{spec['tool']['version']}-{sha(folder / 'requirements.lock')[:12]}"
    if has(computer, f"{place}/.ready"):
        return place
    needed = (info.get("space") or {}).get("Linux") or 0
    if computer["system"].startswith("Linux") and computer["free"] < needed:
        raise Problem(f"Not enough free space on {name}: {info['name']} needs about {human(needed)}, and {human(computer['free'])} is free", "no_space")
    task.tell(f"Installing {info['name']} on {name}. This is needed once and can take a while", at_once=True)
    to, uv = tilde(place), shlex.quote(computer["uv"])
    ssh(computer["host"], f"mkdir -p {to} && cat > {to}/requirements.lock", (folder / "requirements.lock").read_bytes())
    script = f"{uv} venv --clear --python {tools.PYTHON} {to}/env && {uv} pip install --require-hashes --python {to}/env/bin/python -r {to}/requirements.lock && touch {to}/.ready"
    log = tasks.place(task.id) / "install.txt"
    with log.open("wb") as out:
        child = subprocess.Popen(["ssh", *SSH, "--", computer["host"], script], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        try:
            while child.poll() is None:
                task.check()
                time.sleep(0.3)
        finally:
            if child.poll() is None:
                child.kill()
    if child.returncode == 255:
        raise Unreachable(f"The connection to {name} broke while installing. Start the run again and it carries on", "no_internet")
    if child.returncode:
        found = tools.install_problem(info["name"], log.read_text(errors="replace").splitlines()[-40:])
        raise Problem(f"{found} ({name})", found.code, found.detail)
    return place


def send(computer, project, run, place):
    """The job folder and there.py. Test questions stay here unless they were released."""
    folder, target = project.folder(run), tilde(folder_there(project, run))

    def keep(info):
        parts = Path(info.name).parts
        away = info.issym() or info.islnk() or parts[1:2] in (("out",), ("env",), (".DS_Store",), ("status.json",)) or info.name == "job/questions/test.jsonl"
        return None if away else info

    pack = io.BytesIO()
    with tarfile.open(fileobj=pack, mode="w:gz") as tar:
        tar.add(folder, "job", filter=keep)
        tar.add(HELPER, "there.py")
    ssh(computer["host"], f"mkdir -p -m 700 {target} && tar xzf - -C {target} && (cd {tilde(place)}/env && pwd) > {target}/env.txt", pack.getvalue(), seconds=1800)


def fetch(computer, project, run, place):
    """What came out, in a new folder here. Links and paths that lead elsewhere are refused."""
    shutil.rmtree(place, ignore_errors=True)
    place.mkdir(parents=True)
    file = place / "back.tar"
    with file.open("wb") as out:
        there(computer, folder_there(project, run), "pack", out=out, seconds=3600)
    try:
        with tarfile.open(file) as tar:
            tar.extractall(place, filter="data")
    except tarfile.TarError as e:
        raise Problem("The results came back damaged. Start it again to fetch them once more", "wrong_file", detail=str(e)) from None
    file.unlink()
    return place / "job"


class Mirror:
    """The numbers of a run there, read here with the same code as for a run on this computer."""

    def __init__(self, place, spec):
        self.place, self.spec, self.after, self.rows, self.source = place, spec, 0, [], None
        shutil.rmtree(place / "mirror", ignore_errors=True)
        (place / "mirror").mkdir(parents=True)
        self.con = sqlite3.connect(place / "mirror/bluefold.db", isolation_level=None)
        self.con.execute("CREATE TABLE metrics (id INTEGER PRIMARY KEY, timestamp TEXT, step INTEGER, metrics TEXT)")
        self.con.execute("CREATE TABLE system_metrics (id INTEGER PRIMARY KEY, timestamp TEXT, metrics TEXT)")

    def add(self, found):
        if found["begun"] and not self.source:
            self.source = metrics.Trackio(self.place / "mirror", found["begun"])
        self.con.executemany("INSERT OR IGNORE INTO metrics VALUES (?, ?, ?, ?)", found["rows"])
        self.con.executemany("INSERT OR IGNORE INTO system_metrics VALUES (?, ?, ?)", found["system"])
        self.after = max([self.after, *(r[0] for r in found["rows"])])
        if self.source and (new := self.source.new()):
            self.rows += new
            write(self.place / "metrics.jsonl", lines(self.rows))

    def shown(self, found):
        """The same fields as the status of a run here."""
        limits, n = self.spec["limits"], found["step"]
        trained = any("loss" in r for r in self.rows)
        if n:
            count = found["answered"].get("practice" if n == 1 else "practice-before", 0)
            reason = f"Answering the practice questions{'' if n == 1 else ' as it was before training'}, {count} of {self.spec['rows']['practice']}"
        else:
            reason = "Training" if trained else "Getting the model"
        left = judge.seconds_left(self.rows, self.source.checks, limits["maxSteps"], limits["evalEvery"]) if trained and not n else None
        begun = datetime.datetime.fromtimestamp(found["begun"], datetime.UTC).isoformat(timespec="seconds") if found["begun"] else None
        return dict(state="running", reason=reason, step=max((r["step"] for r in self.rows), default=0), totalSteps=limits["maxSteps"], secondsLeft=left, warnings=judge.warnings(self.rows),
                    startedAt=begun, logTail=found["log"], **judge.practice(self.rows, running=True))


@contextlib.contextmanager
def only_one(task, name):
    """One run at a time on each computer. The lock disappears with its process."""
    while True:
        with locked(home() / f".computer-{name}.lock", wait=0.5) as mine:
            if mine:
                yield
                return
        task.tell(f"Waiting for another run on {name}", at_once=True)
        task.check()


def pause(task, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        task.check()
        time.sleep(0.1)


def work(task, root, run, name, steps):
    project, computer, place = Project(root), known(name), tasks.place(task.id)
    folder, target, training = project.folder(run), folder_there(project, run), "train" in steps
    spec = read_json(folder / "job.json")
    if training:
        for old in ("live.json", "metrics.jsonl"):
            (place / old).unlink(missing_ok=True)
    mirror = Mirror(place, spec)

    def patiently(what, *args):
        """A broken connection does not end anything there, so try again until it is back or somebody cancels."""
        while True:
            try:
                return what(*args)
            except Unreachable:
                task.tell(f"No connection to {name}. The run goes on there, and Bluefold tries again", at_once=True)
                if training and (last := read_json(place / "live.json")):
                    write_json(place / "live.json", dict(last, reason=task.status["reason"], secondsLeft=None))
                pause(task, PATIENCE)

    with only_one(task, name):
        task.tell(f"Connecting to {name}", at_once=True)
        before = there(computer, target, "look", 0) if has(computer, f"{target}/state.json") else {}
        if training and not before:
            computer = look(name)  # the cards and the free space as they are now
            tool = install(task, name, computer, folder)
            task.tell(f"Copying the job to {name}", at_once=True)
            send(computer, project, run, tool)
        elif not training and before.get("steps") != steps:
            questions = lines(data.questions(project.test(run))).encode()
            ssh(computer["host"], f"cat > {tilde(target)}/job/questions/test.jsonl", questions)
        if before.get("steps") != steps or not (before["alive"] or before["ended"]):
            card = max(computer["cards"], key=lambda c: c["memory"] - c["used"])["index"] if spec["device"] == "cuda" and computer["cards"] else ""
            while not (said := there(computer, target, "start", card, project.time_limit(run) or "", *steps))["started"]:
                task.tell(f"Waiting for {said['busy']}, which is still going on there", at_once=True)
                pause(task, LOOK)
        while True:
            found = patiently(there, computer, target, "look", mirror.after)
            if training:
                mirror.add(found)
                write_json(place / "live.json", mirror.shown(found))
                task.tell(read_json(place / "live.json")["reason"])
            else:
                part = "test-before" if found["step"] == 0 else "test"
                task.tell("Answering the test questions" + (" as it was before training" if found["step"] == 0 else ""), done=found["answered"].get(part, 0), total=len(project.test(run)), unit="questions")
            if len(found["rows"]) == ROWS:
                continue  # there are more numbers to fetch
            if found["ended"] or not found["alive"]:
                break
            pause(task, LOOK)
        task.tell(f"Bringing the results back from {name}", at_once=True)
        back = patiently(fetch, computer, project, run, place / "back")
        try:
            return taken(project, run, back, found) if training else tested(project, run, back, found)
        finally:
            for part in ("back", "mirror"):
                shutil.rmtree(place / part, ignore_errors=True)


def taken(project, run, back, found):
    """Into the project, checked against what was sent."""
    if not (back / "out").is_dir():
        raise Problem("The run ended there before training started", "tool_failed", detail="\n".join(found["log"]))
    result = import_job(project, back, found["stopped"])
    base = project.folder(run) / "answers/practice-before.jsonl"
    if result["state"] == "finished" and base.is_file():
        answers.keep(project, run, "practice", base, base=True)
    return dict(run=run, state=result["state"], reason=result["reason"])


def tested(project, run, back, found):
    if found["stopped"] or any(found["codes"]) or not found["ended"]:
        raise Problem("The test questions could not be answered there", "tool_failed", detail="\n".join(found["log"]))
    result = {}
    for base in (True, False):
        file = answers.file_of(project, run, "test", base)
        shutil.copyfile(back / "answers" / file.name, file)
        result[file.stem] = answers.keep(project, run, "test", file, base)
    return result


def template(model, revision=None, think=False):
    """(name, full revision, its chat template with thinking off or on), without downloading the model here."""
    about = models.info(model, revision)
    with tempfile.TemporaryDirectory(prefix="bluefold-") as place:
        for f in about["files"]:
            if f["name"] in ("chat_template.jinja", "tokenizer_config.json", "special_tokens_map.json"):
                target = Path(place) / f["name"]
                with models.fetch(f"{models.endpoint()}/{model}/resolve/{about['revision']}/{f['name']}", page=about["link"]) as answer:
                    target.write_bytes(answer.read(50_000_000))
                if models.hash_of(target, f["kind"], f["size"]) != f["hash"]:
                    raise Problem(f"{f['name']} is not the file it should be, so it was refused", "wrong_file")
        return model, about["revision"], models.shown(Path(place), think)[0]
