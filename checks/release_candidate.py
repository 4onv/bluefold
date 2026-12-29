"""Find a tested release build for this commit. A cache miss runs the full pipeline."""

import argparse
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime

ARTIFACTS = {
    "client-mac-arm64", "client-mac-intel", "client-windows", "client-linux", "release-wheel", "release-checksums",
}
WAIT_SECONDS = 12 * 60


def api(path):
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"
    return json.loads(subprocess.check_output(["gh", "api", endpoint], timeout=30))


def complete(run, *, patch=False):
    """Reject partial listings, failed checks and expired or ambiguous packages."""
    root = f"runs/{run['id']}"
    jobs = api(root + "/jobs?per_page=100")
    checks = [j for j in jobs["jobs"] if j["name"] == "checksums"]
    if jobs["total_count"] != len(jobs["jobs"]) or len(checks) != 1:
        return False
    check = checks[0]
    if (check["status"] != "completed" or check["conclusion"] != "success" or check["head_sha"] != run["head_sha"]
            or check["run_id"] != run["id"] or check["run_attempt"] != run["run_attempt"]):
        return False

    result = api(root + "/artifacts?per_page=100")
    required = {"release-wheel", "release-checksums"} if patch else ARTIFACTS
    files = [f for f in result["artifacts"] if f["name"].startswith("client-") or f["name"] in ARTIFACTS]
    if (result["total_count"] != len(result["artifacts"]) or len(files) != len(required)
            or {f["name"] for f in files} != required or len({f["id"] for f in files}) != len(files)):
        return False
    now = datetime.now(UTC)
    for item in files:
        source = item["workflow_run"]
        if (source["id"] != run["id"] or source["head_sha"] != run["head_sha"]
                or source["head_branch"] != run["head_branch"]
                or source["repository_id"] != run["repository"]["id"]
                or source["head_repository_id"] != run["repository"]["id"]
                or item["expired"] is not False or datetime.fromisoformat(item["expires_at"]) <= now
                or item["size_in_bytes"] <= 0 or not re.fullmatch(r"sha256:[0-9a-f]{64}", item["digest"])):
            return False
    return True


def discover(branch, *, patch=False):
    sha = os.environ["GITHUB_SHA"]
    current = int(os.environ["GITHUB_RUN_ID"])
    repo = os.environ["GITHUB_REPOSITORY"]
    repo_id = int(os.environ["GITHUB_REPOSITORY_ID"])
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        page = api(f"workflows/release.yml/runs?head_sha={sha}&per_page=100")
        candidates = [
            r for r in page["workflow_runs"]
            if r["id"] != current and r["path"] == ".github/workflows/release.yml"
            and r["event"] in ("push", "workflow_dispatch") and r["head_branch"] == branch and r["head_sha"] == sha
            and r["repository"]["id"] == r["head_repository"]["id"] == repo_id
            and r["repository"]["full_name"] == r["head_repository"]["full_name"] == repo
            # A successful promotion rehearsal copies only the checksums. The original run owns the installers.
            and not (r["event"] == "workflow_dispatch" and r.get("display_title") == "Rehearse package reuse"
                     and r["status"] == "completed" and r["conclusion"] == "success")
        ]
        if not candidates:
            return ""
        # Do not fall back to an older green result after a newer failure.
        run = max(candidates, key=lambda r: int(r["id"]))
        run_id = int(run["id"])
        if run["status"] == "completed":
            if run["conclusion"] == "success" and complete(run, patch=patch):
                print(f"Reusing verified release artifacts from run {run_id} at {sha}.")
                return str(run_id)
            print(f"Run {run_id} has no complete, successful release build.")
            return ""
        if time.monotonic() >= deadline:
            print(f"Stopped waiting for release candidate {run_id}.")
            return ""
        print(f"Waiting for release candidate {run_id} ({run['status']}).", flush=True)
        time.sleep(15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", action="store_true", help="Require the wheel and checksums only.")
    parser.add_argument("--rehearse", action="store_true", help="Look only on this manually dispatched branch.")
    args = parser.parse_args()
    branch = "main"
    if args.rehearse:
        if os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch" or os.environ["GITHUB_REF_TYPE"] != "branch":
            parser.error("--rehearse requires a manual branch run")
        branch = os.environ["GITHUB_REF_NAME"]
    try:
        source = discover(branch, patch=args.patch)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"Could not verify the candidate ({type(exc).__name__}).")
        source = ""
    if not source:
        print("Building the application patch." if args.patch else "Building all packages from this commit.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
        print(f"source={source}", file=handle)


if __name__ == "__main__":
    main()
