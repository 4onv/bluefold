"""Draft checks never execute selected sources on the host or approve a file write."""

import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from bluefold import agents, api, code_checks, platforms
from bluefold.engine import Problem

pytestmark = pytest.mark.skipif(platforms.WINDOWS, reason="Editing source files requires WSL on Windows")
SOURCE = "# PRIVATE source\nRETRIES = 1\n"
TEST = """import unittest
from agent import RETRIES

class Policy(unittest.TestCase):
    def test_new(self):
        self.assertEqual(RETRIES, 2)
    def test_previous(self):
        self.assertEqual(RETRIES, 1)
"""
EDIT = dict(path="agent.py", old="RETRIES = 1", new="RETRIES = 2")


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    folder = tmp_path.resolve() / "code"
    folder.mkdir()
    (folder / "agent.py").write_text(SOURCE)
    (folder / "test_agent.py").write_text(TEST)
    (folder / "other.py").write_text("raise AssertionError('UNSELECTED')")
    return folder


def draft(root, monkeypatch, files=None, edits=None):
    request = api.code_preview(str(root), files or ["agent.py", "test_agent.py"], "Change the retry limit.")
    answer = dict(summary="Adjusted the limit.", edits=edits or [EDIT])
    with monkeypatch.context() as patch:
        patch.setattr(agents, "ask", lambda *args, **kwargs: dict(answer=answer))
        result = api.draft_code(request["id"], "codex", approved=True)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: pytest.fail("Unexpected provider request"))
    return result["id"]


def test_offline_syntax_checks_both_copies_without_applying(root, monkeypatch):
    (root / "setup.py").write_text("\ufeffraise RuntimeError('Do not import selected files')")
    (root / "rules.json").write_text('{"too": NaN}')
    (root / "other.txt").write_text("Not Python")
    key = draft(root, monkeypatch, ["agent.py", "setup.py", "rules.json", "other.txt"],
                [dict(EDIT, new="RETRIES = ("), dict(path="rules.json", old="NaN", new="4")])
    result = api.check_code(key)
    files = {row["path"]: row for row in result["files"]}
    assert files["agent.py"]["before"] == dict(ok=True, line=None)
    assert files["agent.py"]["after"] == dict(ok=False, line=2)
    assert not files["rules.json"]["before"]["ok"] and files["rules.json"]["after"]["ok"]
    assert files["setup.py"]["before"]["ok"] and not files["setup.py"]["changed"]
    assert files["other.txt"]["after"] is None
    assert result["testIssue"] and not result["tests"]
    assert "PRIVATE" not in json.dumps(result)
    assert (root / "agent.py").read_text() == SOURCE
    with pytest.raises(Problem, match="Review the diff"):
        api.apply_code(key)
    api.discard_code(key)
    with pytest.raises(Problem, match="no longer"):
        api.check_code(key)


def test_kernel_and_training_draft_checks_only_parse_supported_files():
    before = {
        "decode.cu": "__global__ void decode() {}",
        "decode.cuh": "__global__ void decode();",
        "train.yaml": "batch_size: 4",
        "triton_kernel.py": "import triton\n@triton.jit\ndef kernel(): pass",
    }
    after = {**before, "decode.cu": "invalid CUDA", "train.yaml": "batch_size: 8"}
    result = code_checks.syntax(before, after)
    files = {row["path"]: row for row in result["files"]}
    for path in ("decode.cu", "decode.cuh", "train.yaml"):
        assert files[path]["before"] is None and files[path]["after"] is None
    assert files["triton_kernel.py"]["after"] == dict(ok=True, line=None)
    assert result["testIssue"] and not result["tests"]


def test_changed_tests_or_sources_and_missing_consent_are_rejected(root, monkeypatch):
    def unexpected(*args):
        pytest.fail("Unexpected container")

    monkeypatch.setattr(code_checks, "_run", unexpected)
    key = draft(root, monkeypatch)
    for consent in [1, False, None, "yes"]:
        with pytest.raises(Problem, match="Approve"):
            api.run_code_tests(key, approved=consent)
    changed = draft(root, monkeypatch, edits=[EDIT, dict(path="test_agent.py", old="2", new="1")])
    assert "unchanged" in api.check_code(changed)["testIssue"]
    with pytest.raises(Problem, match="unchanged"):
        api.run_code_tests(changed, approved=True)
    (root / "test_agent.py").write_text(TEST + "# changed")
    for fn in (api.check_code, lambda key: api.run_code_tests(key, approved=True)):
        with pytest.raises(Problem, match="source files changed"):
            fn(key)


def test_docker_arguments_are_fixed_and_only_selected_python_reaches_stdin(root, monkeypatch):
    (root / "intro.md").write_text("PRIVATE notes")
    key = draft(root, monkeypatch, ["agent.py", "test_agent.py", "intro.md"])
    monkeypatch.setattr(code_checks, "_docker", lambda: "/usr/bin/docker")
    monkeypatch.setenv("DOCKER_HOST", "tcp://must-never-contact.example:2375")
    popen = subprocess.Popen
    calls = []

    def run(args, **kwargs):
        assert args[:3] == ["/usr/bin/docker", "--host", "unix:///var/run/docker.sock"]
        assert {"--pull=never", "--read-only", "--network=none", "--rm", "--memory=192m", "--cpus=1",
                "--pids-limit=24", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                "--log-driver=none", code_checks._IMAGE, "--entrypoint=/usr/bin/timeout"} <= set(args)
        assert not any(s.startswith(("-v", "--volume", "--mount", "-e", "--env")) for s in args)
        assert str(root) not in str(args) and "PRIVATE" not in str(args)
        assert kwargs["cwd"] != str(root) and kwargs["env"] == {"PATH": os.defpath}
        calls.append(args)
        # A stand-in for the Docker client reads the packet as data. No selected code runs.
        stub = f"expected = {TEST!r}\n" + """
import json, sys
files, tests = json.load(sys.stdin)
assert files.keys() == {"agent.py", "test_agent.py"} and tests == ["test_agent.py"]
assert files["test_agent.py"] == expected
passed = "RETRIES = 2" in files["agent.py"]
print(json.dumps({"test_new": "passed" if passed else "failed", "test_old": "failed" if passed else "passed"}))
"""
        return popen([sys.executable, "-I", "-S", "-c", stub], **kwargs)

    monkeypatch.setattr(subprocess, "Popen", run)
    pair = api.run_code_tests(key, approved=True)
    assert len(calls) == 2 and calls[0] != calls[1]
    assert pair == dict(before=1, after=1, fixed=1, regressed=1,
                        cases=[dict(name="test_new", before="failed", after="passed"),
                               dict(name="test_old", before="passed", after="failed")])
    assert (root / "agent.py").read_text() == SOURCE


def test_stop_prevents_the_second_run_and_keeps_the_draft(root, monkeypatch):
    key = draft(root, monkeypatch)
    started = threading.Event()

    def run(files, tests, stop):
        assert files["agent.py"] == SOURCE
        started.set()
        assert stop.wait(5)
        return {"test_a": "failed"}

    monkeypatch.setattr(code_checks, "_run", run)
    with ThreadPoolExecutor(1) as worker:
        work = worker.submit(api.run_code_tests, key, approved=True)
        assert started.wait(5)
        with pytest.raises(Problem, match="running"):
            api.run_code_tests(key, approved=True)
        assert api.stop_code_tests(key) == {"stopped": True}
        with pytest.raises(Problem, match="stopped"):
            work.result(timeout=5)
    assert api.stop_code_tests(key) == {"stopped": False}
    assert api.check_code(key)["files"]
    assert (root / "agent.py").read_text() == SOURCE


def test_unavailable_runtime_and_different_case_ids_cannot_show_success(root, monkeypatch):
    key = draft(root, monkeypatch)
    monkeypatch.setattr(code_checks, "_docker", lambda: None)
    assert "local Docker" in api.check_code(key)["testIssue"]
    with pytest.raises(Problem, match="local Docker"):
        api.run_code_tests(key, approved=True)
    results = iter([{"old": "passed"}, {"new": "passed"}])
    monkeypatch.setattr(code_checks, "_run", lambda *args: next(results))
    with pytest.raises(Problem, match="different cases"):
        api.run_code_tests(key, approved=True)


@pytest.mark.skipif(os.environ.get("BLUEFOLD_TEST_DOCKER") != "1", reason="Optional pinned local Docker image")
def test_local_container_pair_reports_a_regression_despite_equal_totals(root, monkeypatch):
    key = draft(root, monkeypatch)
    pair = api.run_code_tests(key, approved=True)
    assert pair["before"] == pair["after"] == pair["fixed"] == pair["regressed"] == 1
    assert pair["cases"] == [
        dict(name="test_agent.Policy.test_new", before="failed", after="passed"),
        dict(name="test_agent.Policy.test_previous", before="passed", after="failed"),
    ]
    assert (root / "agent.py").read_text() == SOURCE
