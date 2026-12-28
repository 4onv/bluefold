"""Run one approved benchmark. No database transaction remains open during network I/O."""

import contextlib
import json
import time
from concurrent.futures import ThreadPoolExecutor

from . import benchmark_transport, benchmarks, traces
from .benchmark_metrics import summarize
from .engine import Problem, tasks
from .engine.files import digest

SIDES = ("before", "after")


def _measure(chat, case, side, timeout):
    start = time.monotonic()
    try:
        reply = chat([{"role": "user", "content": case["prompt"]}], side["maxTokens"], side["temperature"], timeout)
    except Problem as exc:
        return dict(status="error", elapsedMs=(time.monotonic() - start) * 1000, error=str(exc),
                    inputTokens=None, outputTokens=None, costUsd=None, response="")
    elapsed = (time.monotonic() - start) * 1000
    status = "passed" if reply["response"].strip() == case["expected"] else "failed"
    if reply["capped"]:
        status = "capped"
    cost = None
    if side["inputPrice"] is not None and reply["inputTokens"] is not None and reply["outputTokens"] is not None:
        cost = (reply["inputTokens"] * side["inputPrice"] + reply["outputTokens"] * side["outputPrice"]) / 1_000_000
    return dict(**reply, costUsd=cost, error=None, status=status, elapsedMs=elapsed)


def _check(task, project, config, preview, source):
    task.check()
    with traces.store(project) as db:
        rows = benchmarks._workload(db, config["version"])
        if digest(rows) != source:
            raise Problem("The workload changed. Review the current cases before running again.", "not_ready")
    benchmarks.check_reserved(project, rows)
    for side in SIDES:
        if benchmark_transport.describe(config[side]["target"]) != preview[side]:
            raise Problem("A destination changed. Review both connections before running again.", "not_ready")


def _run(task, project, preview, record, cases, observations, seconds):
    config = record["config"]
    limit = config["concurrency"]
    labels = dict(before="Baseline", after="Candidate")
    errors = dict.fromkeys(SIDES, 0)
    with contextlib.ExitStack() as stack:
        clients = {}
        for side in SIDES:
            task.check()
            task.tell("Connecting to " + labels[side].lower(), done=0)
            clients[side] = stack.enter_context(benchmark_transport.open_target(preview[side]))
        for _ in range(config["warmup"]):
            for side in SIDES:
                _check(task, project, config, preview, record["source"])
                task.tell("Warming up " + labels[side].lower(), done=record["done"])
                reply = _measure(clients[side], cases[0], config[side], config["timeout"])
                record["done"] += 1
                if reply["error"]:
                    raise Problem(f"{labels[side]} warmup failed. {reply['error']}", "tool_failed")
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=limit))
        for attempt in range(config["repeats"]):
            # Alternate the order for each wave. Never run A and B against the same GPU simultaneously.
            for batch, start in enumerate(range(0, len(cases), limit)):
                chunk = cases[start:start + limit]
                for side in (SIDES if (batch + attempt) % 2 == 0 else SIDES[::-1]):
                    _check(task, project, config, preview, record["source"])
                    task.tell(f"{labels[side]} · Attempt {attempt + 1} of {config['repeats']}", done=record["done"])
                    begin = time.monotonic()
                    jobs = [pool.submit(_measure, clients[side], row, config[side], config["timeout"]) for row in chunk]
                    replies = [future.result() for future in jobs]
                    seconds[side] += time.monotonic() - begin
                    failure = None
                    with traces.store(project, writing=True) as db:
                        for i, answer in enumerate(replies, start):
                            db.execute("INSERT INTO benchmark_answers VALUES (?,?,?,?,?)",
                                       (task.id, i, attempt, side, json.dumps(answer, allow_nan=False)))
                            observations.append(dict(case=i, attempt=attempt, side=side,
                                                     **{k: answer[k] for k in ("status", "elapsedMs", "inputTokens",
                                                                              "outputTokens", "costUsd")}))
                            errors[side] = errors[side] + 1 if answer["error"] else 0
                            if errors[side] == 3:
                                failure = answer["error"]
                        record["done"] += len(replies)
                        benchmarks.update(db, record)
                    task.tell(done=record["done"], at_once=True)
                    task.check()
                    if failure:
                        raise Problem(f"{labels[side]} failed three requests in a row. {failure}", "tool_failed")


def work(task, project, stamp):
    with traces.store(project, writing=True) as db:
        record = benchmarks.get(db, task.id)
        if record["state"] != "waiting":
            raise Problem("This benchmark has already started.", "not_ready")
        record.update(state="running", reason="Checking the approved inputs")
        benchmarks.update(db, record)

    observations = []
    seconds = dict.fromkeys(SIDES, 0.0)
    try:
        task.check()
        preview, config, cases = benchmarks.packet(project, record["config"], stamp)
        if (any(record[k] != preview[k] for k in SIDES) or digest(cases) != record["source"]
                or record["total"] != preview["requests"] or record["config"] != config):
            raise Problem("The saved benchmark differs from its approval. Review it again.", "not_ready")
        _run(task, project, preview, record, cases, observations, seconds)
        record.update(state="done", reason="Benchmark finished")
    except tasks.Cancelled:
        record.update(state="cancelled", reason="Cancelled. Completed requests may still incur charges.")
        raise
    except Problem as exc:
        record.update(state="failed", reason=str(exc))
        raise
    except Exception:
        record.update(state="failed", reason="The benchmark stopped unexpectedly. Check the connections and workload.")
        raise Problem(record["reason"], "tool_failed") from None
    finally:
        if observations:
            record["summary"] = summarize(observations, len(record["names"]), record["config"]["repeats"],
                                          seconds["before"], seconds["after"])
        with traces.store(project, writing=True) as db:
            benchmarks.update(db, record)
    return dict(id=task.id)
