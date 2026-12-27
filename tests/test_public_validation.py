"""Offline checks for the read-only verification of a published release."""

import io
import json
import subprocess

import pytest
import yaml

from checks import publish, verify_release

SHA = "a" * 40
PAGES = "b" * 40
TAG = "v1.2.3"
WORKFLOW = "verify-release.yml"
TITLE = f"Verify refs/tags/{TAG} for {PAGES}"
RUN = dict(id=72, event="workflow_dispatch", head_sha=SHA, display_title=TITLE,
           head_branch=TAG, head_repository={"full_name": publish.REPO},
           path=f".github/workflows/{WORKFLOW}", status="completed", conclusion="success")
JOBS = [dict(name=name, conclusion="success") for name in ("downloads", "website")]


def test_read_only_workflow_runs_independent_checks_on_a_pinned_checkout():
    workflow = yaml.load((publish.ROOT / RUN["path"]).read_text(), Loader=yaml.BaseLoader)
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert workflow["run-name"] == "Verify ${{ github.ref }} for ${{ inputs.pages_sha || 'preview' }}"
    job = workflow["jobs"]["verify"]
    assert job["strategy"]["matrix"]["check"] == ["downloads", "website"]
    assert job["strategy"]["fail-fast"] == "false"
    assert job["steps"][0]["with"] == {"persist-credentials": "false", "ref": "${{ github.sha }}"}
    downloads, site = job["steps"][-2:]
    assert "--release-sha" in downloads["run"] and "--site-only" in site["run"]


def test_website_job_does_not_fetch_release_assets(monkeypatch):
    calls = []
    monkeypatch.setattr(verify_release, "verify_site", calls.append)
    monkeypatch.setattr(verify_release, "fetch", lambda *_: pytest.fail("unexpected release request"))
    verify_release.main(["--site-only"])
    assert len(calls) == 1
    with pytest.raises(SystemExit):
        verify_release.main(["--site-only", "--release-sha", SHA])


def test_public_release_must_target_the_commit_being_verified(monkeypatch):
    data = json.dumps(dict(tag_name=TAG, draft=False, prerelease=False, target_commitish=PAGES)).encode()
    monkeypatch.setattr(verify_release, "fetch", lambda _: io.BytesIO(data))
    with pytest.raises(ValueError, match="another commit"):
        verify_release.latest(TAG[1:], SHA)


@pytest.mark.parametrize("updated", [True, False])
def test_deploy_dispatches_after_upload_and_resumes_the_same_pages_commit(monkeypatch, updated):
    previous = "c" * 40 if updated else PAGES
    events = []

    def git(*args):
        events.append(args)
        if args[0] == "rev-parse":
            return {"FETCH_HEAD": previous, SHA + ":site": "tree",
                    previous + "^{tree}": "old" if updated else "tree"}[args[1]]
        if args[0] == "commit-tree":
            return PAGES

    monkeypatch.setattr(publish, "git", git)
    monkeypatch.setattr(publish, "verify_public", lambda *args: events.append(args))
    publish.deploy(TAG, SHA)
    assert events[-1] == (TAG, SHA, PAGES)
    assert [cmd for cmd in events if cmd[0] == "push"] == (
        [("push", "origin", PAGES + ":refs/heads/gh-pages")] if updated else [])


def test_local_downloads_require_explicit_opt_in(monkeypatch):
    calls = []
    monkeypatch.setattr(publish, "git", lambda *_: SHA)
    monkeypatch.setattr(publish, "verify_public", lambda *_: pytest.fail("unexpected dispatch"))
    monkeypatch.setattr(subprocess, "run", lambda args, **kwargs: calls.append(args))
    publish.deploy(TAG, SHA, verify_locally=True)
    assert calls == [[publish.sys.executable, "checks/verify_release.py", "--site", "--release-sha", SHA]]


@pytest.fixture
def remote(monkeypatch):
    runs, polls, writes = [], [], []

    def respond(endpoint):
        if endpoint == f"actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&head_sha={SHA}&per_page=100":
            return {"workflow_runs": list(runs)}
        if endpoint == "actions/runs/72/jobs":
            return {"jobs": JOBS}
        assert endpoint == "actions/runs/72"
        return polls.pop(0) if polls else RUN

    def dispatch(*args):
        writes.append(args)
        return b'{"workflow_run_id":72}'

    monkeypatch.setattr(publish, "api", respond)
    monkeypatch.setattr(publish, "run", dispatch)
    monkeypatch.setattr(publish.time, "sleep", lambda _: None)
    return runs, polls, writes


def test_rehearsals_unrelated_commits_and_failed_runs_are_not_reused(remote):
    runs, polls, writes = remote
    runs.extend([RUN | dict(id=73, head_sha=PAGES), RUN | dict(id=74, path="other.yml"),
                 RUN | dict(id=75, display_title=TITLE.replace("tags", "heads")),
                 RUN | dict(id=76, display_title=TITLE.replace(PAGES, SHA)), RUN | dict(id=12, conclusion="failure")])
    polls.append(RUN | dict(status="queued", conclusion=None))
    publish.verify_public(TAG, SHA, PAGES)
    assert len(writes) == 1
    assert writes[0][:3] == (publish.GH, "api", f"repos/{publish.REPO}/actions/workflows/{WORKFLOW}/dispatches")
    assert f"ref={TAG}" in writes[0] and f"inputs[pages_sha]={PAGES}" in writes[0]
    assert not polls


@pytest.mark.parametrize("status", ["in_progress", "completed"])
def test_resume_reuses_an_existing_check_for_the_same_deployment(remote, status):
    runs, _, writes = remote
    runs.append(RUN | dict(status=status))
    publish.verify_public(TAG, SHA, PAGES)
    assert not writes


def test_lost_dispatch_response_is_reconciled_without_repeating_the_write(remote, monkeypatch):
    runs, _, writes = remote

    def lost(*args):
        writes.append(args)
        runs.append(RUN)
        raise subprocess.TimeoutExpired("gh", 120)

    monkeypatch.setattr(publish, "run", lost)
    publish.verify_public(TAG, SHA, PAGES)
    assert len(writes) == 1


def test_lost_dispatch_without_matching_run_never_downloads_or_retries(remote, monkeypatch):
    _, _, writes = remote
    monkeypatch.setattr(publish, "run", lambda *args: writes.append(args))
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: pytest.fail("unexpected local download"))
    with pytest.raises(ValueError, match="No verification run"):
        publish.verify_public(TAG, SHA, PAGES)
    assert len(writes) == 1


@pytest.mark.parametrize("change", [
    dict(id=73), dict(head_sha=PAGES), dict(path="other.yml"), dict(display_title="Verify preview"),
    dict(event="push"), dict(head_branch="main"), dict(head_repository={"full_name": "example/other"}),
    dict(conclusion="cancelled"), dict(conclusion="failure"),
])
def test_verification_fails_closed_on_any_mismatch(remote, change):
    _, polls, _ = remote
    polls.append(RUN | change)
    with pytest.raises(ValueError):
        publish.verify_public(TAG, SHA, PAGES)


def test_a_skipped_check_is_not_a_success(remote, monkeypatch):
    monkeypatch.setitem(JOBS[1], "conclusion", "skipped")
    with pytest.raises(ValueError, match="download and website"):
        publish.verify_public(TAG, SHA, PAGES)
