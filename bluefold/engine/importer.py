"""Bring in work done elsewhere: our own job folder from another computer, or a run made without us."""

import re
import shutil
from pathlib import Path

from . import Problem, answers, job, judge, metrics
from .files import lines, now, read_json, sha, write, write_json
from .run import KEPT, results, times

SKIP = shutil.ignore_patterns("env", "cache", "hf-home", ".watcher", ".stop", "status.json", "watcher.log")


def import_job(project, folder, stopped=None):
    """(a) A job folder that ran on another computer. `stopped`: who ended it there, "you" or "time_limit 15"."""
    if stopped is not None and not (isinstance(stopped, str) and re.fullmatch(r"you|time_limit \d+(\.\d+)?", stopped)):
        raise Problem('Who stopped the run must be "you", or "time_limit" and the minutes, such as "time_limit 15"')
    folder = Path(folder).absolute()
    given = read_json(folder / "job.json")
    if given is None:
        raise Problem(f"{folder} is not a job folder: job.json is missing", "not_found")
    made = next((e for e in project.events() if e["event"] == "created" and e.get("jobId") == given.get("jobId")), None)
    if not made:
        raise Problem("This job was not made in this project, so nobody can tell whether it was changed. Import its metrics, adapter and answers instead", "not_found")
    if folder == project.folder(made["run"]):
        raise Problem("This folder is already in the project")
    spec = job.verify(folder, made["jobSha"])
    if links := [p for p in folder.rglob("*") if p.is_symlink() and p.relative_to(folder).parts[0] in ("out", "answers", "log.txt")
                 and not {"cache", "hf-home"} & set(p.relative_to(folder).parts)]:
        raise Problem(f"Refused: {links[0].relative_to(folder)} is a link")
    if not (folder / "out").is_dir():
        raise Problem("This job has not run yet. On the other computer: bash run.sh", "not_ready")

    test = project.same_test(made["set"])
    with project.lock():
        run = made["run"]
        if (project.folder(run) / "status.json").exists() or not project.folder(run).is_dir():
            # The original has its own result, which stays. This is another run of the same job.
            run = project.next_run()
        target = project.folder(run)
        target.mkdir(parents=True, exist_ok=True)
        # Test questions stay in the project; test answers are checked below.
        shutil.copytree(folder, target, ignore=lambda d, names: SKIP(d, names) | ({"test.jsonl"} & set(names)), dirs_exist_ok=True)
        if run != made["run"]:
            keep = {k: v for k, v in made.items() if k not in ("at", "event", "run", "tag")}
            project.add("created", run, **{**keep, "testSet": test, "copyOf": made["run"]})
        project.add("imported", run, ranOn="another computer")
    ended = read_json(folder / "out/exit.json") or {}
    status = results(project, run, ended.get("exitCode"), stopped)
    status["startedAt"], status["endedAt"] = times(folder)
    write_json(target / "status.json", dict(status, importedAt=now(), ranOn="another computer"))
    with project.lock():
        project.add("ended", run, **{k: status[k] for k in (*KEPT, "startedAt")})
    result = dict(run=run, **{k: status[k] for k in ("state", "reason", "practiceLoss", "practiceLossBefore", "practiceLossAfter", "practiceLossWhy", "note")}, answers={}, tool=spec["tool"]["name"])
    for part in ("practice", "test"):
        path = folder / "answers" / f"{part}.jsonl"
        if path.is_file() and status["state"] == "finished":
            try:
                result["answers"][part] = answers.keep(project, run, part, path) if part == "practice" else answers.bring(project, run, path, part)
            except Problem as e:
                result["answers"][part] = {"problem": str(e)}
    return result


def import_outside(project, metrics_file=None, adapter=None, answers_file=None, part="practice", name="", data_set=None):
    """(b) A run made without us. We say so everywhere it is shown."""
    if not (metrics_file or adapter or answers_file):
        raise Problem("Give at least one of metrics, adapter and answers")
    kind, total, rows = metrics.read(metrics_file) if metrics_file else (None, None, [])
    if adapter:
        adapter = Path(adapter)
        # https://huggingface.co/docs/peft/v0.22.0/en/developer_guides/checkpoint
        if not (adapter / "adapter_config.json").is_file() or not (adapter / "adapter_model.safetensors").is_file():
            raise Problem("An adapter folder needs adapter_config.json and adapter_model.safetensors", "not_found")
        if any((adapter / f).is_symlink() for f in ("adapter_config.json", "adapter_model.safetensors")):
            raise Problem("The adapter files are links. Bring the files themselves")
    sets = [e["set"] for e in project.events() if e["event"] == "created" and e.get("set")]
    data_set = next((s for s in sets if data_set in (s, project.set_name(s))), data_set) or (sets[-1] if sets else None)
    if data_set and data_set not in sets:
        raise Problem(f"No data set called {data_set}", "not_found")
    test = project.same_test(data_set) if data_set else None
    if answers_file:
        if not data_set:
            raise Problem("This project has no questions yet, so the answers cannot be checked. Make a job first")
        if part == "test" and not test:
            raise Problem("This data set has no test questions yet, so the answers cannot be checked", "not_ready")
        answers.align(project.read_rows(project.root / "data/tests" / f"{test}.jsonl", "test questions") if part == "test" else project.rows(data_set, part), answers_file)

    info = {}
    if adapter:
        try:
            info = read_json(adapter / "adapter_config.json")
        except ValueError:
            raise Problem("adapter_config.json is not JSON") from None
    with project.lock():
        run = project.next_run()
        folder = project.folder(run)
        folder.mkdir(parents=True)
        if metrics_file:
            write(folder / "metrics.jsonl", lines(rows))
            shutil.copyfile(metrics_file, folder / ("given-" + Path(metrics_file).name))
        if adapter:
            (folder / "out").mkdir()
            for f in ("adapter_config.json", "adapter_model.safetensors"):
                shutil.copyfile(adapter / f, folder / "out" / f)
        project.add(
            "created", run, origin="made elsewhere, settings not checked", tool=None, model=info.get("base_model_name_or_path"),
            set=data_set, testSet=test, metricsFrom=kind, metricsSha=sha(metrics_file) if metrics_file else None, **({"userNote": name} if name else {}),
        )
    step, bad = max((r["step"] for r in rows), default=0), judge.bad_step(rows)
    if bad is not None:
        state, why, reason = "failed", "not_a_number", f"The loss is not a number at step {bad}."
    elif total and step >= total:
        state, why, reason = "finished", "done", f"The metrics reach the last of {total} steps"
    else:
        state, why, reason = "unknown", "unknown", "Nothing here shows how the process ended"
    status = dict(
        state=state, endedBy=why, reason=reason, exitCode=None, step=step, totalSteps=total, warnings=judge.warnings(rows), adapter=job.adapter_sha(folder), **judge.practice(rows),
    )
    write_json(folder / "status.json", dict(status, importedAt=now(), ranOn="made elsewhere, settings not checked"))
    with project.lock():
        project.add("ended", run, **status)
    result = dict(run=run, origin="made elsewhere, settings not checked", metricsFrom=kind, **status)
    if answers_file:
        result["answers"] = answers.bring(project, run, answers_file, part)
    return result
