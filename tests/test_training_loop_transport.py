"""Reviewed GPU destinations with a real detached worker and a local substitute for ssh."""

import json
import os
import signal
import time

import pytest

from bluefold import api, computers, there
from bluefold.engine import Problem, tasks
from bluefold.engine.project import Project

from .test_computers import box, ended, made, until  # noqa: F401
from .test_improve import done


def setup_linux_box(folder):
    """Model a Linux GPU host and preserve the real practice answer file format."""
    uname = folder / "bin/uname"
    uname.write_text('#!/bin/sh\ncase "$1" in -s) echo Linux;; -m) echo x86_64;; esac\n')
    uname.chmod(0o755)
    python = folder / "fake-python"
    head, _, _ = python.read_text().partition("out.write_text(")
    python.write_text(head + r"""
import hashlib
def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
spec = json.loads(pathlib.Path("job.json").read_text())
model = spec['base']['model'] + '@' + spec['base']['revision'][:12]
if not base:
    model += '+' + hashlib.sha256(pathlib.Path("out/adapter_model.safetensors").read_bytes()).hexdigest()[:12]
size = spec['limits']['answersAtOnce']
rows = [json.loads(q) for q in open(f"questions/{part}.jsonl")]
with out.open("w") as f:
    for i, q in enumerate(rows):
        meta = dict(model=model, endpoint="local", temperature=0, maxTokens=spec['limits']['maxNewTokens'],
                    limitParameter="max_tokens", inputHash=digest(q.get("input", q.get("messages"))),
                    promptHash=digest(spec["systemPrompt"] or ""))
        if size > 1:
            ids = [r["id"] for r in rows[i // size * size:i // size * size + size]]
            meta["group"] = dict(key=digest(ids)[:12], size=len(ids))
        correct = not base and (i != 0 or spec['limits']['maxSteps'] != 10)
        print(json.dumps(dict(id=q["id"], response="yes" if correct else "no", meta=meta, inputTokens=7,
                              capped=False, finishReason="stop")), file=f)
""")


@pytest.fixture
def linux_box(box):  # noqa: F811
    setup_linux_box(box)
    return box


def test_pinned_transport(linux_box, place):
    api.add_computer("box", "me@box")
    target = computers.loop_target("box")
    assert target == dict(name="box", host="me@box", index="1", nameOfGPU="NVIDIA L4", memory=23034)
    p = Project(place)
    run = made(place)
    # Free memory changed after review. The card choice must stay fixed.
    gpu = linux_box / "bin/nvidia-smi"
    gpu.write_text(gpu.read_text().replace("20000", "1"))
    (p.folder(run) / "answers/test.jsonl").write_text("PRIVATE_TEST")
    (p.folder(run) / "private-notes.txt").write_text("PRIVATE_NOTES")
    task = computers.start(p, run, "box", target=target, deadline=time.time() + 120)
    assert task["about"]["target"] == target
    assert next(e for e in p.events() if e["event"] == "sent")["target"] == target
    row = until(run, ended)
    remote = next((linux_box / "home/.bluefold/jobs").iterdir())
    assert not any((remote / file).exists() for file in ("job/questions/test.jsonl", "job/answers/test.jsonl", "job/private-notes.txt"))
    assert there.state(remote)["deadline"] > 0
    assert row["state"] == "finished"
    assert row["answers"]["practice"]["matches"] == 29 and row["answers"]["practice-before"]["matches"] == 0
    result = api.training_comparison(".", run)
    assert result["comparable"] and result["practice"]["fixed"] == 29, result["reasons"]
    assert json.loads((linux_box / "env.json").read_text())["CUDA_VISIBLE_DEVICES"] == "1"


def test_preview_is_local_and_start_rejects_changes(linux_box, place, monkeypatch):
    api.add_computer("box", "me@box")
    monkeypatch.setattr(computers, "ssh", lambda *args, **kwargs: pytest.fail("preview cannot connect"))
    target = computers.loop_target("box")
    p, run = Project(place), made(place)
    for invalid in (dict(host="me@another"), dict(index="0", memory=5000), dict(nameOfGPU="other")):
        with pytest.raises(Problem, match="changed"):
            computers.start(p, run, "box", target={**target, **invalid})
    with pytest.raises(Problem, match="expired"):
        computers.start(p, run, "box", target=target, deadline=time.time() - 1)
    assert computers.where(p, run) is None
    record = computers.known("box")
    for change in (dict(cards=[]), dict(system="Darwin arm64"), dict(uv=None)):
        computers.write_json(computers.file(), dict(box=dict(record, **change)))
        with pytest.raises(Problem):
            computers.loop_target("box")
    computers.write_json(computers.file(), dict(box=dict(record, host="other")))
    with pytest.raises(Problem, match="changed"):
        computers.start(p, run, "box", target=target)
    assert not tasks.listing("away")


def test_worker_refuses_missing_card_before_upload(linux_box, place):
    api.add_computer("box", "me@box")
    p, run = Project(place), made(place)
    target = computers.loop_target("box")
    gpu = linux_box / "bin/nvidia-smi"
    gpu.write_text(gpu.read_text().replace("NVIDIA L4", "NVIDIA A100"))
    task = computers.start(p, run, "box", target=target)
    stopped = tasks.wait_for(task["id"], 30)
    assert stopped["state"] == "failed" and stopped["code"] == "changed", stopped
    assert not (linux_box / "home/.bluefold/jobs").exists()


def test_remote_deadline_stops_before_next_step_and_cannot_relaunch(tmp_path):
    folder = tmp_path / "attempt"
    (folder / "job").mkdir(parents=True)
    (folder / "go").touch()
    (folder / "env.txt").write_text("unused")
    there.save(folder, card="1", steps=["train", "answer practice"], deadline=time.monotonic() - 1)
    there.work(folder, "1", "", "train", "answer practice")
    status = there.state(folder)
    assert status["ended"] and status["stopped"].startswith("time_limit") and not status["codes"]
    assert there.start_loop(folder, "1", "", "10", "train", "answer practice")["started"]
    assert there.state(folder) == status
    with pytest.raises(ValueError):
        there.start_loop(folder, "0", "", "10", "train", "answer practice")


def test_cancel_during_install_does_not_launch(linux_box, place):
    api.add_computer("box", "me@box")
    p, run = Project(place), made(place)
    uv = linux_box / "bin/uv"
    uv.write_text(uv.read_text().replace("import pathlib", "import time; time.sleep(2)\nimport pathlib"))
    task = computers.start(p, run, "box", target=computers.loop_target("box"))
    until(run, lambda row: "Installing" in (row["reason"] or ""))
    computers.stop(p, run)
    assert tasks.view(task["id"])["state"] == "cancelled"
    assert not (linux_box / "home/.bluefold/jobs").exists()


def test_resume_and_stop_keep_the_approved_ssh_destination(linux_box, place):
    ssh = linux_box / "here/ssh"
    ssh.write_text(ssh.read_text().replace("mood = (box", "assert host == 'me@box'\nmood = (box"))
    api.add_computer("box", "me@box")
    p, run = Project(place), made(place, settings={"maxSteps": 1000})
    target = computers.loop_target("box")
    deadline = time.time() + 120
    task = computers.start(p, run, "box", target=target, deadline=deadline)
    watched = until(run, lambda row: row["step"] >= 1)
    computers.write_json(computers.file(), dict(box=dict(computers.known("box"), host="other")))
    worker = tasks.raw(task["id"])["worker"]
    os.killpg(worker, signal.SIGKILL)
    # Require a fresh measurement from the replacement worker, not a cached frame.
    until(run, lambda row: row["step"] > watched["step"] and tasks.raw(task["id"]).get("worker") != worker)
    resumed = tasks.view(task["id"])
    assert resumed["about"]["target"] == target and resumed["about"]["deadline"] == deadline
    assert api.stop(".", run)["endedBy"] == "you"
    assert sum("start_loop" in line for line in (linux_box / "commands.txt").read_text().splitlines()) == 1


def add_gpu_readings(folder):
    """Create deterministic device samples and token rates alongside the test trainer's real Trackio log."""
    sft = folder / "sft.py"
    insert = '''
    if "train_loss" in m:
        batch = c["per_device_train_batch_size"]
        m["train_tokens_per_second"] = 200 + 10 * batch
        readings = {"gpu/0/allocated_memory": 8 + batch, "gpu/0/total_memory": 23034 / 1024}
        con.execute("INSERT INTO system_metrics (timestamp, metrics) VALUES (?, ?)",
                    (datetime.datetime.now(datetime.timezone.utc).isoformat(), json.dumps(readings).encode()))
'''
    sft.write_text(sft.read_text().replace("def log(step, **m):", "def log(step, **m):" + insert))


def test_loop_verifies_speed_and_memory_on_the_remote_gpu(linux_box, place):
    add_gpu_readings(linux_box)
    api.add_computer("box", "me@box")
    p, run = Project(place), made(place)
    target = computers.loop_target("box")
    computers.start(p, run, "box", target=target)
    assert until(run, ended)["state"] == "finished"
    for goal, batch, before, after, unit in (("speed", 8, 240, 280, "tok/s"), ("memory", 2, 12, 10, "GiB")):
        args = dict(project=".", run=run, on="box", goal=goal, setting="batch", values=[batch], minutes=5, runs=2)
        packet = api.training_loop_preview(**args)
        assert packet["target"] == target and not packet["needsReference"] and packet["candidates"], packet
        task = done(api.start_training_loop(**args, stamp=packet["stamp"], approved=True))
        assert task["state"] == "done", task
        session = next(s for s in api.improvements(".") if s["id"] == task["id"])
        trial, = session["rounds"]
        assert trial["changed"] == {"batch": batch}
        result = trial["result"]
        assert result["status"] == "improved" and session["best"] == trial["run"], result
        assert result["before"] == before and result["after"] == after and result["unit"] == unit
        assert result["samples"] == 10 and result["paired"] == 30 and not result["regressed"]
    assert len(p.runs()) == 3 and not p.used()
    assert all(e["target"] == target for e in p.events() if e["event"] == "sent")
