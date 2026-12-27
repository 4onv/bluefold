"""The only real processes these tests start are private synthetic Python workflows."""

import json
import os
import signal
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from bluefold import platforms, traces, workflow_runner
from bluefold.engine import Problem, tasks
from bluefold.workflow_runner import configured, workflows

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "agent-eval" / "refund_workflow.py"
SECRET = "PRIVATE_DATA"
POSIX = pytest.mark.skipif(os.name == "nt", reason="Run external programs in WSL 2")


@pytest.fixture
def config(tmp_path, monkeypatch):
    folder = tmp_path / "profile"
    folder.mkdir()
    monkeypatch.setenv("BLUEFOLD_HOME", str(folder))
    monkeypatch.setenv("BLUEFOLD_TEST_SECRET", SECRET)
    monkeypatch.chdir(tmp_path)
    return folder / "workflows.json"


def install(config, command):
    config.write_text(json.dumps({"demo": {"name": "Demo", "command": command}}), encoding="utf-8")
    return configured("demo")


def program(config, code):
    return install(config, [sys.executable, "-I", "-c", code])


def test_only_explicit_config_is_read_and_approval_binds_arguments(config, tmp_path):
    elsewhere = tmp_path / "workflows.json"
    elsewhere.write_text(json.dumps({"demo": {"name": "Demo", "command": [sys.executable]}}))
    assert workflows() == []
    for key in ("demo", str(elsewhere), {}, None):
        with pytest.raises(Problem):
            configured(key)
    original = install(config, [sys.executable, SECRET])
    assert workflows() == [dict(id="demo", name="Demo")]
    assert SECRET not in repr(original) + original.stamp
    assert configured("demo").stamp == original.stamp
    with pytest.raises(FrozenInstanceError):
        original.name = "Changed"
    updated = install(config, [sys.executable, "replacement"])
    assert updated.stamp != original.stamp
    if os.name != "nt":
        with pytest.raises(Problem, match="changed"):
            original.run("test", "")
    config.unlink()
    if os.name != "nt":
        config.symlink_to(elsewhere)
        with pytest.raises(Problem):
            workflows()


@pytest.mark.parametrize("bad", [
    "{PRIVATE_DATA", "[]", '{"demo":{},"demo":{"name":"Demo","command":["/a"]}}',
    json.dumps({"invalid id": {"name": "Bad", "command": [sys.executable]}}),
    *(json.dumps({"demo": {"name": SECRET, "command": cmd}}) for cmd in
      ("anything", [], [123], ["./relative", SECRET], [sys.executable, "\0"], [sys.executable, {}])),
    json.dumps({"demo": {"name": "Bad", "command": [sys.executable], "env": {"SECRET": SECRET}}}),
    " " * workflow_runner.MAX_BYTES + "{}",
])
def test_reject_bad_configuration_without_dumping_values(config, bad):
    config.write_text(bad, encoding="utf-8")
    with pytest.raises(Problem) as error:
        workflows()
    assert SECRET not in json.dumps(error.value.as_dict())


@POSIX
def test_standard_input_empty_directory_and_process_environment(config):
    script = """import json, os, sys
from pathlib import Path
assert not list(Path.cwd().iterdir())
assert Path.home().samefile(Path.cwd())
assert not any(k in os.environ for k in ('BLUEFOLD_HOME', 'BLUEFOLD_TEST_SECRET', 'PYTHONPATH'))
assert len(sys.argv) == 1
request = json.load(sys.stdin)
assert set(request) == {'task', 'instruction'}
print("PRIVATE_DATA", file=sys.stderr)
print(json.dumps(dict(response=request['task'] + request['instruction'], toolCalls=2, toolErrors=1,
                      inputTokens=8, outputTokens=3, costUsd=0.25, verdict='pass')))
"""
    task = 'Ünicode\n"; echo UNEXPECTED; $(echo bad)'
    result = program(config, script).run(task, "Use the receipt")
    assert 0 < result.pop("durationMs") < workflow_runner.TIMEOUT * 1000
    assert result == dict(response=task + "Use the receipt", toolCalls=2, toolErrors=1,
                          inputTokens=8, outputTokens=3, costUsd=.25, verdict="pass")
    bare = program(config, """print('{"response":"ok"}')""").run("task", "")
    assert bare == dict(response="ok", toolCalls=0, toolErrors=0, durationMs=bare["durationMs"])


@POSIX
def test_sample_changes_only_unavailable_lookups(config, tmp_path):
    runner = install(config, [sys.executable, str(SAMPLE)])
    traces.examples(tmp_path)
    with traces.store(tmp_path) as db:
        cases = list(traces.regression(db, "1.7").values())
    for instruction, count in [("Report the refund status.", 6), ("If the result is unavailable, reply unknown.", 8)]:
        results = [runner.run(row["prompt"], instruction) for row in cases]
        assert sum(r["response"] == case["expected"] for r, case in zip(results, cases, strict=True)) == count
        assert sum(r["toolErrors"] for r in results) == 2
        assert all(r["toolCalls"] == 1 and "costUsd" not in r and "inputTokens" not in r for r in results)


@pytest.mark.parametrize("invalid", [
    [], {}, {"response": " "}, {"response": "a" * 16001},
    *(dict(response=SECRET, **fields) for fields in [
        dict(toolCalls=True), dict(toolErrors=1), dict(toolCalls=-1), dict(toolErrors=-1), dict(toolCalls=2**53),
        dict(outputTokens=1.5), dict(inputTokens=False), dict(costUsd=float("nan")), dict(costUsd=-1),
        dict(verdict="OK"), dict(costUsd=None), dict(durationMs=0), dict(logs="sensitive"),
    ]),
])
def test_untrusted_measurements_are_never_passed_through(invalid):
    with pytest.raises(Problem) as error:
        workflow_runner._validated(json.dumps(invalid).encode(), 3)
    assert SECRET not in json.dumps(error.value.as_dict())


@POSIX
@pytest.mark.parametrize("script", [
    'print("PRIVATE_DATA")', '''print('{"response":"ok","response":"PRIVATE_DATA"}')''',
    'raise RuntimeError("PRIVATE_DATA")', 'print("x"*131073)', 'import sys; sys.stdout.buffer.write(bytes([255]))',
])
def test_output_errors_hide_process_details(config, script, capsys):
    with pytest.raises(Problem) as error:
        program(config, script).run(SECRET, SECRET)
    assert SECRET not in json.dumps(error.value.as_dict())
    assert capsys.readouterr() == ("", "")


@POSIX
def test_missing_program_hides_command_and_path(config, tmp_path):
    runner = install(config, [str(tmp_path / SECRET)])
    with pytest.raises(Problem) as error:
        runner.run("task", "")
    assert SECRET not in json.dumps(error.value.as_dict())


@POSIX
@pytest.mark.parametrize("script", [
    "import time; time.sleep(30)",
    "import os, time; os.close(1); time.sleep(30)",
    "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])",
])
def test_timeout_terminates_the_process_group(config, script, monkeypatch):
    monkeypatch.setattr(workflow_runner, "TIMEOUT", .3)
    killed = []
    original = os.killpg

    def terminate(pid, sig):
        killed.append((pid, sig))
        original(pid, sig)

    monkeypatch.setattr(os, "killpg", terminate)
    with pytest.raises(Problem, match="timed out"):
        program(config, script).run("task", "")
    (pid, sig), = killed
    assert pid != os.getpgrp() and sig == signal.SIGKILL


@POSIX
def test_worker_can_cancel_during_a_silent_process(config):
    count = 0

    def cancel():
        nonlocal count
        count += 1
        if count == 3:
            raise tasks.Cancelled

    with pytest.raises(tasks.Cancelled):
        program(config, "import time; time.sleep(30)").run("task", "", check=cancel)


def test_native_windows_requires_wsl(config, monkeypatch):
    runner = install(config, [sys.executable])
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem, match="WSL"):
        runner.run("task", "")
