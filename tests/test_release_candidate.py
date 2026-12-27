"""Release reuse must keep the same revision, workflow, repository and six verified inputs."""

import subprocess
import sys

import pytest

from checks import release_candidate as candidate

SHA = "a" * 40
REPO = {"full_name": "bluefold-ai/bluefold", "id": 7}


@pytest.fixture
def release(monkeypatch, tmp_path):
    for name, value in dict(SHA=SHA, RUN_ID="20", REPOSITORY=REPO["full_name"], REPOSITORY_ID="7", EVENT_NAME="push",
                            REF_TYPE="tag", REF_NAME="v1.2.3", OUTPUT=str(tmp_path / "output")).items():
        monkeypatch.setenv("GITHUB_" + name, value)
    monkeypatch.setattr(sys, "argv", ["release_candidate.py"])
    build = dict(id=17, path=".github/workflows/release.yml", head_branch="main", head_sha=SHA, event="push",
                 repository=REPO, head_repository=REPO, status="completed", conclusion="success", run_attempt=1)
    check = dict(run_id=17, run_attempt=1, head_sha=SHA, name="checksums", status="completed", conclusion="success")
    source = dict(id=17, head_branch="main", head_sha=SHA, repository_id=7, head_repository_id=7)
    files = [dict(id=i, name=name, workflow_run=source.copy(), size_in_bytes=123,
                  expired=False, expires_at="2099-01-01T00:00:00Z", digest="sha256:" + "a" * 64)
             for i, name in enumerate(sorted(candidate.ARTIFACTS), start=1)]
    files.append(dict(name="wsl-runtime"))
    responses = {
        f"workflows/release.yml/runs?head_sha={SHA}&per_page=100": {"workflow_runs": [build, build | {"id": 20}]},
        "runs/17/jobs?per_page=100": {"jobs": [check], "total_count": 1},
        "runs/17/artifacts?per_page=100": {"artifacts": files, "total_count": len(files)},
    }
    monkeypatch.setattr(candidate, "api", responses.__getitem__)
    return build, check, files


@pytest.mark.parametrize("event", ["push", "workflow_dispatch"])
def test_main_can_supply_tag_build(release, tmp_path, event):
    release[0]["event"] = event
    candidate.main()
    assert (tmp_path / "output").read_text() == "source=17\n"


@pytest.mark.parametrize("change", [
    dict(event="pull_request"), dict(event="pull_request_target"), dict(head_branch="v1.2.3"),
    dict(head_branch="other"), dict(head_sha="b" * 40), dict(id=20), dict(path=".github/workflows/desktop.yml"),
    dict(repository=REPO | {"id": 8}), dict(head_repository=REPO | {"full_name": "other/bluefold"}),
    dict(head_repository=None), dict(conclusion="failure"), dict(conclusion="cancelled"),
])
def test_wrong_run_triggers_full_build(release, tmp_path, change):
    release[0].update(change)
    candidate.main()
    assert (tmp_path / "output").read_text() == "source=\n"


@pytest.mark.parametrize("change", [
    dict(name="another-job"), dict(conclusion="failure"), dict(conclusion="skipped"),
    dict(status="in_progress"), dict(run_id=18), dict(head_sha="b" * 40), dict(run_attempt=2),
])
def test_checksums_job_is_required(release, change):
    release[1].update(change)
    assert not candidate.discover("main")


@pytest.mark.parametrize("change", [
    dict(expired=True), dict(expires_at="2021-01-01T00:00:00Z"), dict(size_in_bytes=0), dict(digest="sha256:abc"),
    dict(name="client-unexpected"), dict(name="release-wheel"), dict(id=2),
])
def test_reject_invalid_or_duplicate_artifact(release, change):
    release[2][0].update(change)
    assert not candidate.discover("main")


@pytest.mark.parametrize("change", [
    dict(head_sha="b" * 40), dict(id=1), dict(head_branch="other"), dict(repository_id=8), dict(head_repository_id=8),
])
def test_artifact_origin_must_match(release, change):
    release[2][0]["workflow_run"].update(change)
    assert not candidate.discover("main")


def test_missing_or_truncated_listing(release):
    release[2].pop()
    assert not candidate.discover("main")


def test_wait_is_bounded_and_rechecks_completion(release, monkeypatch):
    build = release[0]
    build["status"] = "in_progress"
    monkeypatch.setattr(candidate.time, "sleep", lambda _: build.update(status="completed"))
    assert candidate.discover("main") == "17"
    build["status"] = "queued"
    monkeypatch.setattr(candidate, "WAIT_SECONDS", 0)
    assert not candidate.discover("main")


def test_rehearsal_on_this_branch_only(release, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["release_candidate.py", "--rehearse"])
    with pytest.raises(SystemExit):
        candidate.main()
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    with pytest.raises(SystemExit):
        candidate.main()
    monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
    monkeypatch.setenv("GITHUB_REF_NAME", "ci/dry-run")
    candidate.main()  # A successful main run cannot satisfy this rehearsal.
    release[0].update(event="workflow_dispatch", head_branch="ci/dry-run")
    for artifact in release[2][:-1]:
        artifact["workflow_run"]["head_branch"] = "ci/dry-run"
    candidate.main()
    assert (tmp_path / "output").read_text() == "source=\nsource=17\n"


def test_unavailable_api_triggers_full_build(release, tmp_path, monkeypatch):
    def offline(_):
        raise subprocess.TimeoutExpired("gh", 30)
    monkeypatch.setattr(candidate, "api", offline)
    candidate.main()
    assert (tmp_path / "output").read_text() == "source=\n"


def test_a_newer_failed_build_blocks_reuse_of_old_artifacts(release, monkeypatch):
    build = release[0]

    def runs_only(endpoint):
        assert endpoint.startswith("workflows/release.yml/runs?")
        return {"workflow_runs": [build, build | dict(id=18, conclusion="failure")]}

    monkeypatch.setattr(candidate, "api", runs_only)
    assert not candidate.discover("main")


@pytest.mark.parametrize(("change", "expected"), [
    ({}, "17"),
    (dict(conclusion="failure"), ""),
    (dict(conclusion="cancelled"), ""),
    (dict(event="push"), ""),
    (dict(display_title="Rehearse package reuse again"), ""),
])
def test_only_successful_manual_rehearsals_leave_the_original_candidate_visible(release, monkeypatch, change, expected):
    build = release[0]
    rehearsal = build | dict(id=18, event="workflow_dispatch", display_title="Rehearse package reuse") | change
    api = candidate.api

    def responses(endpoint):
        if endpoint.startswith("workflows/release.yml/runs?"):
            return {"workflow_runs": [rehearsal, build]}
        if endpoint.startswith("runs/18/jobs?"):
            return {"jobs": [], "total_count": 0}
        return api(endpoint)

    monkeypatch.setattr(candidate, "api", responses)
    assert candidate.discover("main") == expected
