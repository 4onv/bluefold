"""Only an unassigned Mac may trigger the alternative hosted image."""

import subprocess

import pytest

from checks import mac_runner as mac


@pytest.fixture
def queue(monkeypatch):
    sent, stopped = [], []
    now = [0]
    monkeypatch.setattr(mac.time, "monotonic", lambda: now[0])

    def sleep(seconds):
        now[0] += seconds
        assert now[0] < 400

    def dispatch(image):
        sent.append((image, now[0]))
        return len(sent)

    monkeypatch.setattr(mac.time, "sleep", sleep)
    monkeypatch.setattr(mac, "dispatch", dispatch)
    monkeypatch.setattr(mac, "api", lambda path, body: stopped.append(path))
    return now, sent, stopped


@pytest.mark.parametrize("arch", ["arm64", "x64"])
def test_long_running_build_never_starts_second_machine(queue, monkeypatch, arch):
    now, sent, stopped = queue
    monkeypatch.setattr(mac, "state", lambda *_: "running" if now[0] < 200 else "ok")
    assert mac.build(arch) == 1
    assert sent == [(mac.POOLS[arch][0], 0)]
    assert not stopped


@pytest.mark.parametrize("arch", ["arm64", "x64"])
@pytest.mark.parametrize("winner", [1, 2])
def test_queue_race_cancels_only_the_unassigned_request(queue, monkeypatch, arch, winner):
    now, sent, stopped = queue

    def state(run, image):
        if run != winner or now[0] < 140:
            return "waiting"
        return "ok" if now[0] >= 220 else "running"

    monkeypatch.setattr(mac, "state", state)
    assert mac.build(arch) == winner
    assert sent == [(mac.POOLS[arch][0], 0), (mac.POOLS[arch][1], 120)]
    assert stopped == [f"runs/{3-winner}/cancel"]


def test_overlapping_builds_cannot_hide_a_failure(queue, monkeypatch):
    now, _, stopped = queue

    def state(run, image):
        if now[0] < 130:
            return "waiting"
        if run == 2 and now[0] >= 150:
            raise ValueError("Smoke test failed")
        return "ok" if run == 1 else "running"

    monkeypatch.setattr(mac, "state", state)
    with pytest.raises(ValueError, match="Smoke test"):
        mac.build("arm64")
    assert not stopped


def test_conflict_when_other_machine_starts_during_cancellation(queue, monkeypatch):
    now, _, _ = queue
    started = set()

    def cancel(path, body):
        started.add(path)
        raise subprocess.CalledProcessError(1, "gh")

    def state(run, image):
        if now[0] >= 180:
            return "ok"
        return "waiting" if run == 1 and not started else "running"

    monkeypatch.setattr(mac, "api", cancel)
    monkeypatch.setattr(mac, "state", state)
    assert mac.build("arm64") == 1
    assert started == {"runs/1/cancel"}


@pytest.mark.parametrize("changes", [dict(head_sha="wrong"), dict(event="push"), dict(head_branch="other"),
                                     dict(head_repository={"full_name": "elsewhere"}), dict(path="other.yml")])
def test_only_exact_worker_can_supply_the_package(monkeypatch, changes):
    monkeypatch.setenv("GITHUB_SHA", "commit")
    monkeypatch.setenv("GITHUB_REF_NAME", "v0.1.4")
    info = dict(head_sha="commit", head_branch="v0.1.4", path=mac.WORKFLOW, head_repository={"full_name": mac.REPO},
                event="workflow_dispatch", status="completed", conclusion="success")
    task = {"name": "Build on macos-15", "conclusion": "success"}
    monkeypatch.setattr(mac, "api", lambda path: info if path == "runs/1" else {"jobs": [task]})
    assert mac.state(1, "macos-15") == "ok"
    with pytest.raises(ValueError):
        mac.state(1, "macos-26")
    info.update(changes)
    with pytest.raises(ValueError):
        mac.state(1, "macos-15")


@pytest.mark.parametrize("outcome", ["cancelled", "failure", "skipped"])
def test_no_retry_after_cancellation_or_test_failure(queue, monkeypatch, outcome):
    _, sent, stopped = queue
    monkeypatch.setenv("GITHUB_SHA", "commit")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    info = dict(head_sha="commit", head_branch="main", path=mac.WORKFLOW, head_repository={"full_name": mac.REPO},
                event="workflow_dispatch", status="completed", conclusion=outcome)
    monkeypatch.setattr(mac, "api", lambda path: info if path == "runs/1" else {"jobs": []})
    with pytest.raises(ValueError):
        mac.build("x64")
    assert len(sent) == 1 and not stopped
