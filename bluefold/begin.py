"""Everything a new run needs, one after the other: install the tool, download the base model, make the run, start it.

It is a task, so it goes on when the window is closed.
"""

import uuid
from pathlib import Path

from . import api, computers
from .engine import Problem, data, job, models, tasks, tools

tasks.WORK["begin"] = __name__
SAMPLES = Path(__file__).parent / "engine/samples"
SMALL = dict(model="HuggingFaceTB/SmolLM2-135M-Instruct", revision="12fd25f77366fa6b3b4b768ec3050bf629380bac")
SYSTEM = "Reply with one word, the team for this message: BILLING, SHIPPING, ACCOUNT, PRODUCT or SALES."


def sample():
    """Made-up support messages, each with the one team that should get it, and settings that learn a good part of it within a minute or two, so there is something left to improve."""
    files = {part: str(SAMPLES / f"{part}.jsonl") for part in ("train", "practice", "test")}
    return dict(files=files, system=SYSTEM, settings=dict(epochs=1, learningRate=0.001, maxNewTokens=8), **SMALL)


def _check_audit(files, method, stamp):
    if stamp is None:  # Existing callers can still use the engine's validation alone.
        return
    report = api.training_data_audit(files["train"], files["practice"], method, files.get("test"))
    if not report["ready"] or report["stamp"] != stamp:
        raise Problem("The data changed. Check your files again before preparing this run.", "changed")


def start(project, files, tool, method="sft", model=None, revision=None, system="", settings=None, note="", on=None, go=True, audit_stamp=None):
    """Say at once what is wrong with the files or the settings, and leave the slow parts to the task."""
    job.settings(tool, method)
    job.checked(settings)
    _check_audit(files, method, audit_stamp)
    data.read_set(files["train"], files["practice"], files.get("test"), method)
    if not on and not computers.exports(tool) and (why := tools.can_run(tool, method)):
        raise Problem(why, "not_supported")
    if on:
        computers.known(on)
    args = dict(project=str(Path(project).absolute()), files=files, tool=tool, method=method, model=model, revision=revision, system=system, settings=settings or {}, note=note, on=on, go=go, audit_stamp=audit_stamp)
    return tasks.begin("begin", dict(project=args["project"], tool=tool, model=model), args, id=f"begin-{uuid.uuid4().hex[:8]}")


def follow(task, other):
    """Show the progress of another task as our own."""
    try:
        while other["state"] not in tasks.ENDED:
            task.check()
            task.tell(other["reason"], done=other["done"], total=other["total"], unit=other["unit"])
            other = tasks.wait_for(other["id"], 0.5)
    except BaseException:
        tasks.cancel(other["id"])
        raise
    if other["state"] != "done":
        raise Problem(other["reason"], other["code"], other["detail"], other["link"])
    task.tell(done=None, total=None, unit=None)


def work(task, project, files, tool, method, model, revision, system, settings, note, on, go, audit_stamp=None):
    if not on and not computers.exports(tool) and not tools.ready(tool):
        follow(task, tools.install(tool))
    if model and not on and (not revision or not models.find_model(model, revision)[2]):
        task.tell(f"Asking about {model}")
        revision = models.info(model, revision)["revision"]
        follow(task, models.download(model, revision))
    task.tell("Making the run")
    _check_audit(files, method, audit_stamp)
    made = api.create_run(project, files["train"], files["practice"], files.get("test"), tool=tool, method=method, model=model, revision=revision, system=system, settings=settings, note=note, on=on, tag=task.id)
    task.tell(result=dict(run=made["run"]))
    if go and (on or not computers.exports(tool)):
        api.start(project, made["run"], on=on)
    return dict(run=made["run"])
