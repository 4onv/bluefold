"""Build one Apple silicon installer, switching pools only when no runner starts."""

import json
import os
import subprocess
import time

REPO = "bluefold-ai/bluefold"
WORKFLOW = ".github/workflows/desktop.yml"
QUEUE_LIMIT = 120


def api(path, body=None):
    args = ["gh", "api", "-H", "X-GitHub-Api-Version: 2026-03-10", f"repos/{REPO}/actions/{path}"]
    if body is not None:
        args.extend(["--method", "POST", "--input", "-"])
    # Never repeat a dispatch after a lost response. Retrying a status read is safe.
    for attempt in range(3):
        try:
            raw = subprocess.check_output(args, input=json.dumps(body).encode() if body is not None else None, timeout=40)
            return json.loads(raw) if raw else {}
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if body is not None or attempt == 2:
                raise
            time.sleep(3)


def dispatch(image):
    result = api("workflows/desktop.yml/dispatches", {
        "ref": os.environ["GITHUB_REF_NAME"], "inputs": {"arm_runner": image},
    })
    run = int(result["workflow_run_id"])
    print(f"{image}: https://github.com/{REPO}/actions/runs/{run}", flush=True)
    return run


def state(run, image):
    info = api(f"runs/{run}")
    if (info["head_sha"] != os.environ["GITHUB_SHA"] or info["path"] != WORKFLOW
            or info["head_repository"]["full_name"] != REPO or info["event"] != "workflow_dispatch"
            or info["head_branch"] != os.environ["GITHUB_REF_NAME"]):
        raise ValueError("Worker must build this exact ref, workflow and commit.")
    jobs = api(f"runs/{run}/jobs?per_page=100")["jobs"]
    worker = next((job for job in jobs if job["name"] == f"Apple silicon on {image}"), None)
    if info["status"] == "completed":
        if info["conclusion"] != "success" or not worker or worker["conclusion"] != "success":
            raise ValueError(f"Apple silicon build {run} did not pass. Inspect the worker before retrying.")
        return "ok"
    return "running" if worker and (worker["runner_name"] or worker["steps"]) else "waiting"


def build():
    image = "macos-15"
    run = dispatch(image)
    started = time.monotonic()
    assigned = False
    while True:
        status = state(run, image)
        if status == "ok":
            return run
        assigned |= status == "running"
        if not assigned and image == "macos-15" and time.monotonic() - started >= QUEUE_LIMIT:
            # Only this child run is cancelled. A failed build, smoke test or
            # operator cancellation must never be interpreted as a slow queue.
            print("No Apple silicon runner after 120s. Trying macos-26.", flush=True)
            api(f"runs/{run}/cancel", {})
            image = "macos-26"
            run = dispatch(image)
        else:
            time.sleep(10)


if __name__ == "__main__":
    run_id = build()
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"run_id={run_id}", file=output)
