"""Read-only job monitoring with no scheduler, SSH host or credentials."""

import json

import pytest

from bluefold import api, computers, platforms, remote_jobs
from bluefold.engine import Problem
from bluefold.engine.files import write_json

QUEUE = "42|RUNNING|12:34|01:00:00|2\n43_7|PENDING|0:00|1-12:00:00|1\n"
ACCOUNT = "42|CANCELLED by 123|00:18:23|01:00:00|2|0:15\n"
RAY = json.dumps([
    dict(submission_id="ray-42", status="RUNNING", start_time=1730000000000, entrypoint="PRIVATE", runtime_env={"secret": "PRIVATE"}),
    dict(job_id="01000000", status="SUCCEEDED", start_time=1730000000000, end_time=1730000010000),
])
LOG = """PRIVATE_NOT_FOR_OUTPUT
CUDA out of memory at /tmp/PRIVATE
steps: 12 loss: 1.5000 iter time (s): 0.250 samples/sec: 32.000
{"global_step":1,"loss":1.4,"PRIVATE":99}
{"global_step":2,"loss":1.2,"prompt":"PRIVATE"}
"""


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(computers, "ssh", lambda *a, **kw: pytest.fail("Unexpected SSH"))
    monkeypatch.setattr(platforms, "WINDOWS", False)
    write_json(computers.file(), {"lab": {"host": "owner@lab"}})
    return dict(computer="lab", host="owner@lab", approved=True)


def test_queue_accounting_and_ray_fields():
    queue = api.remote_jobs("squeue", text=QUEUE + "unrecognized\n")
    assert queue["skipped"] == 1 and len(queue["jobs"]) == 2
    assert queue["jobs"][0] == dict(id="42", status="RUNNING", elapsed="12:34", limit="01:00:00",
                                    nodes=2, exitCode=None, canRead=True)
    assert queue["jobs"][1]["id"] == "43_7"
    history = api.remote_jobs("sacct", text=ACCOUNT)["jobs"][0]
    assert history["status"] == "CANCELLED" and history["exitCode"] == "0:15"
    ray = api.remote_jobs("ray", text=RAY)
    submission, driver = ray["jobs"]
    assert submission["id"] == "ray-42" and submission["canRead"] and not driver["canRead"]
    assert driver["ended"] == 1730000010000 and "PRIVATE" not in json.dumps(ray)
    assert api.remote_jobs("squeue", text="") == dict(jobs=[], skipped=0)


@pytest.mark.parametrize("source", ["slurm-log", "ray-log"])
def test_logs_only_return_supported_metrics_and_counted_signals(source):
    text = "x" * 66000 + "\n" + LOG
    result = api.remote_jobs(source, text=json.dumps(dict(logs=text)) if source == "ray-log" else text)
    assert result["clipped"] and "PRIVATE" not in json.dumps(result)
    assert result["signals"][0]["label"] == "GPU out of memory"
    by_kind = {item["kind"]: item["metrics"] for item in result["training"]}
    values = {item["key"]: item["last"] for item in by_kind["DeepSpeed"]}
    assert values == dict(loss=1.5, step_time=0.25, samples_per_second=32)
    assert by_kind["JSONL"][0]["points"] == [[1, 1.4], [2, 1.2]]


@pytest.mark.parametrize("source,text", [
    ("squeue", "42|RUNNING|1:00|1:00|3|8"), ("sacct", QUEUE), ("ray", "{}"), ("ray-log", '{"logs":null}'),
    ("squeue", QUEUE * 501), ("ray", "x" * (2 * 1024 * 1024 + 1)), ("custom", "echo"), ("ray", '[{"status":"UNKNOWN"}]'),
])
def test_unsupported_inputs_rejected(source, text):
    with pytest.raises(Problem):
        api.remote_jobs(source, text=text)


def test_saved_host_and_every_log_need_fresh_explicit_approval(isolated, monkeypatch):
    for option in ({"approved": 1}, {"approved": False}, {"host": "different"}, {"host": None},
                   {"computer": "unknown"}, {"job": "123"}, {"text": QUEUE}):
        with pytest.raises(Problem):
            api.remote_jobs("squeue", **(isolated | option))
    for source in ("slurm-log", "ray-log"):
        for job in ("/tmp/file", "../42", "42;exit", "$(id)", "-h", "a/b", "id\n42", None):
            with pytest.raises(Problem):
                api.remote_jobs(source, job=job, **isolated)
        with pytest.raises(Problem) as error:
            api.remote_jobs(source, job="42", **(isolated | {"approved": False}))
        assert error.value.code == "needs_permission"
    write_json(computers.file(), {"lab": {"host": "other@lab"}})
    with pytest.raises(Problem, match="changed"):
        api.remote_jobs("sacct", **isolated)
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem, match="WSL"):
        api.remote_jobs("ray", **isolated)
    assert len(api.remote_jobs("ray", text=RAY)["jobs"]) == 2


@pytest.mark.parametrize("source,job,response", [
    ("squeue", None, QUEUE), ("sacct", None, ACCOUNT), ("slurm-log", "43_7", LOG),
    ("ray", None, RAY), ("ray-log", "ray-42", json.dumps(dict(logs=LOG))),
])
def test_ssh_uses_a_fixed_read_only_helper(isolated, monkeypatch, source, job, response):
    calls = []

    def fake(host, command, given, seconds):
        calls.append((host, command, given, seconds))
        return response.encode()

    monkeypatch.setattr(computers, "ssh", fake)
    assert api.remote_jobs(source, job=job, **isolated) == api.remote_jobs(source, text=response)
    (host, command, script, timeout), = calls
    assert host == "owner@lab" and timeout == 20
    assert command.split() == ["python3", "-I", "-S", "-", source] + ([job] if job else [])
    assert script == remote_jobs._SCRIPT.encode() and host.encode() not in script
    assert b'HTTPConnection("127.0.0.1", 8265' in script and b'request("GET"' in script
    assert b"O_NOFOLLOW" in script and b"--me" in script and b"--allocations" in script
    assert not any(command in script for command in [b"sbatch", b"scancel", b"shell=True", b"POST", b"DELETE"])
    compile(script, "<isolated helper>", "exec")


def test_remote_errors_do_not_echo_ssh_diagnostics(isolated, monkeypatch):
    def failed(*args, **kwargs):
        raise Problem("PRIVATE", "no_internet", detail="PRIVATE")

    monkeypatch.setattr(computers, "ssh", failed)
    with pytest.raises(Problem) as error:
        api.remote_jobs("ray", **isolated)
    assert "PRIVATE" not in str(error.value) and not error.value.detail
