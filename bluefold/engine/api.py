"""The one way to do each thing, for the command line and for the app. Described in API.md.

Everything in and out is plain JSON. Nothing is printed. What cannot be done raises Problem.
"""

import functools
import json

from ..platforms import require_training
from . import Problem, __version__, data, importer, judge
from . import answers as _answers
from . import ask as _ask
from . import compare as _compare
from . import job as _job
from . import models as _models
from . import results as _results
from . import run as _run
from . import tasks as _tasks
from . import tools as _tools
from .files import read_json, read_lines, sha
from .project import Project

__all__ = [
    "Problem", "add_model", "answer", "answers", "ask", "cancel", "check_files", "close_model", "compare", "comparisons", "count_tokens", "create_run", "download",
    "import_answers", "import_job", "import_run", "install", "metrics", "model_info", "models", "practice_text", "read_results", "release", "remove", "run",
    "runs", "search_models", "set_test", "set_time_limit", "settings", "start", "stop", "task", "tasks", "tools", "version",
]

FIELDS = (
    "run", "folder", "tool", "toolVersion", "toolInstalled", "method", "model", "revision", "set", "rows", "ignored", "settings", "origin", "tag", "userNote",
    "note", "createdAt", "state", "reason", "endedBy", "startedAt", "endedAt", "step", "totalSteps", "secondsLeft", "practiceLoss", "practiceLossBefore",
    "practiceLossAfter", "practiceLossWhy", "warnings", "answers", "testQuestions", "logTail",
    "device", "thinking", "thinkingNote",
)


def call(f):
    """Errors of the file system become a Problem, and nothing but JSON goes out."""

    @functools.wraps(f)
    def inner(*args, **options):
        try:
            return json.loads(json.dumps(f(*args, **options), allow_nan=False))
        except OSError as e:
            raise _tasks.os_problem(e) from None

    return inner


def version():
    return __version__


# Tasks


@call
def task(id, wait=0):
    return _tasks.wait_for(id, wait)


@call
def tasks(kind=None):
    return _tasks.listing(kind)


@call
def cancel(id):
    return _tasks.cancel(id)


# Tools


@call
def tools():
    return _tools.listing()


@call
def install(tool, project=None, run=None):
    require_training()
    job = None
    if run is not None:
        p = Project(project)
        made = p.made(run)
        if made["origin"] != "made here" or made["tool"] != tool:
            raise Problem(f"{run} was not made with {tool}")
        job = p.folder(run)
        _job.verify(job, made["jobSha"])
    return _tools.install(tool, job)


@call
def remove(tool, version=None):
    return _tools.remove(tool, version)


@call
def settings(tool, method):
    return _job.settings(tool, method)


# Base models


@call
def models():
    return _models.listing()


@call
def add_model(folder, name=None):
    require_training()
    return _models.add(folder, name)


@call
def search_models(query: str) -> list[str]:
    return _models.search(query)


@call
def model_info(name, revision=None):
    found = _models.info(name, revision)
    return {**found, "files": [{k: f[k] for k in ("name", "size")} for f in found["files"]]}


@call
def download(name, revision=None):
    require_training()
    return _models.download(name, revision)


# Before a run


@call
def check_files(train, practice, test=None, method="sft"):
    parts, ignored = data.read_set(train, practice, test, method)
    return dict(rows={"test": 0, **{k: len(v) for k, v in parts.items()}}, ignored=ignored)


@call
def count_tokens(questions, model=None, revision=None, project=None, run=None, system=None, max_new_tokens=0, limit=None, thinking=False):
    require_training()
    return _ask.count_tokens(questions, model, revision, project, run, system, max_new_tokens, limit, thinking)


@call
def ask(questions, model=None, revision=None, project=None, run=None, base=False, system=None, max_new_tokens=None, tool=None, thinking=False):
    require_training()
    return _ask.ask(questions, model, revision, project, run, base, system, max_new_tokens, tool, thinking)


@call
def close_model():
    return _ask.close_model()


# Runs


def practice_text(value):
    return None if value is None else judge.TEXT[value]


@call
def create_run(project, train, practice, test=None, tool="trl", method="sft", model=None, revision=None, model_dir=None, system="", chat_template=None,
               device=None, settings=None, note="", tag=None, thinking=False):
    require_training()
    p = Project(project)
    if tag is not None and (not isinstance(tag, str) or not 0 < len(tag.strip()) <= 200):
        raise Problem("The tag must be a text of 1 to 200 characters")
    if already := p.tagged(tag):  # before the files are read: after a crash they may be gone
        made = dict(run=already["run"], created=False)
    else:
        made = _job.create(p, (train, practice, test), tool, method, model=model, revision=revision, model_dir=model_dir, system=system,
                           chat_template=chat_template, device=device, note=note, settings_=settings, tag=tag, think=thinking)
    event = p.made(made["run"])
    row = next(r for r in p.runs() if r["run"] == made["run"])
    used = p.used()
    return dict(run=made["run"], created=made["created"], tag=event.get("tag"), folder=str(p.folder(made["run"])), rows=row["rows"], ignored=row["ignored"],
                notes=event.get("notes", []), device=event.get("device"), thinking=event.get("thinking"), configCheck=event["configCheck"], testQuestionsUsed=p.has_test(made["run"]) and any(r.key in used for r in p.test(made["run"])))


@call
def set_test(project, run, test):
    return _answers.set_test(Project(project), run, test)


@call
def set_time_limit(project, run, minutes):
    require_training()
    _run.set_time_limit(Project(project), run, minutes)
    return one(project, run)


def shown(p, row, installed):
    """The same fields for every tool. What is not known is null."""
    folder = p.folder(row["run"])
    row = {**dict.fromkeys(FIELDS), "warnings": [], "answers": {}, "ignored": {}, **row}
    row["folder"], row["step"] = str(folder), row["step"] or 0
    if row["state"] == "ready":
        row["reason"] = row["reason"] or "Not started"
    if None in (row["settings"], row["device"]) and (spec := read_json(folder / "job.json")):
        row["settings"] = row["settings"] or {**spec["limits"], "seed": spec["seed"]}  # made before version 0.2
        row["device"] = spec.get("device")  # made before version 0.6
    if row["origin"] == "made here" and row["tool"]:
        packages = folder / "requirements.lock"
        row["toolInstalled"] = packages.is_file() and sha(packages) in installed
    return row


@call
def runs(project):
    p = Project(project)
    for row in p.runs():
        if row["state"] not in ("ready", *_run.ENDED) and p.folder(row["run"]).exists():
            _run.refresh(p, row["run"])
    installed = {i["lock"] for i in _tools.installed()}
    return [shown(p, row, installed) for row in p.runs()]


def one(project, run):
    p = Project(project)
    p.made(run)
    status = _run.refresh(p, run) or {} if p.folder(run).exists() else {}
    row = next(r for r in p.runs() if r["run"] == run)
    return shown(p, {**row, **status}, {i["lock"] for i in _tools.installed(row.get("tool"))})


@call
def run(project, run):
    return one(project, run)


@call
def metrics(project, run, after=0):
    p = Project(project)
    p.made(run)
    path = p.folder(run) / "metrics.jsonl"
    rows = read_lines(path) if path.exists() else []
    return dict(rows=rows[after:], next=max(after, len(rows)))


@call
def start(project, run):
    require_training()
    p = Project(project)
    _run.start(p, run)
    return one(project, run)


@call
def stop(project, run):
    require_training()
    _run.stop(Project(project), run)
    return one(project, run)


@call
def answer(project, run, part="practice", base=False):
    require_training()
    return _answers.answer(Project(project), run, part, base)


@call
def answers(project, run, part="practice", base=False):
    return _answers.listing(Project(project), run, part, base)


@call
def release(project, run):
    return _answers.release(Project(project), run)


@call
def import_job(project, folder, stopped=None):
    return importer.import_job(Project(project), folder, stopped)


@call
def import_run(project, metrics=None, adapter=None, answers=None, part="practice", name="", data_set=None):
    return importer.import_outside(Project(project), metrics, adapter, answers, part, name, data_set)


@call
def import_answers(project, run, file, part="practice"):
    return _answers.bring(Project(project), run, file, part)


# Results made anywhere, compared without training


@call
def read_results(file):
    return _results.describe(file)


@call
def compare(old, new=None, project=None, metric=None, task=None, model=None, new_metric=None, new_task=None, new_model=None, lower_is_better=None):
    if project is None:
        raise Problem("Say which project keeps this comparison")
    return _compare.compare(Project(project), old, new, metric, task, model, new_metric, new_task, new_model, lower_is_better)


@call
def comparisons(project):
    return _compare.listing(Project(project))
