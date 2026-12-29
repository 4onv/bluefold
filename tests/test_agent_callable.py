"""Only trusted temporary programs run here. No hosted model or network is needed."""

import json
import os
import py_compile
import sys
from pathlib import Path

import pytest

from bluefold import agent_callable, platforms, workflow_runner
from bluefold.engine import Problem, tasks

POSIX = pytest.mark.skipif(os.name == "nt", reason="Run local agent functions in WSL 2")


@pytest.fixture
def source(tmp_path):
    path = tmp_path.resolve() / "source" / "src" / "agent.py"
    path.parent.mkdir(parents=True)
    return path


def test_discovery_is_static_and_ranks_text_entry_points():
    code = """raise RuntimeError("never imported")
def format_reply(text): pass
def answer(task: str, /, retry=True): pass
async def run_agent(task: 'str', *, debug=False): pass
def agent(task): pass
def summarize(task: str | None = None): pass
class Client:
    def invoke(self): pass
def _helper(text): pass
def no_input(): pass
def two_required(text, user): pass
def keyword_only(*, text): pass
def missing_key(text, *, key): pass
def typed(count: int): pass
def batch(prompts: list[str]): pass
def stream(prompt): yield prompt
def shadowed(text): pass
def shadowed(): pass
"""
    assert agent_callable.functions(code) == ["run_agent", "agent", "answer", "format_reply", "summarize"]
    assert agent_callable.functions("def broken(") == []
    # Some Python versions reject very deep expressions during parsing.
    nested = "def query(text: " + "int | " * 1200 + "int): pass"
    assert agent_callable.functions(nested) == []


@POSIX
def test_project_interpreter_is_bound_to_preview(source):
    root = source.parents[1]
    original = agent_callable.interpreter_stamp(str(root))
    assert Path(agent_callable.interpreter(str(root))).is_absolute()
    for name in ("venv", ".venv"):
        python = root / name / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.symlink_to(sys.executable)
        assert agent_callable.interpreter(str(root)) == str(python)
        current = agent_callable.interpreter_stamp(str(root))
        assert current != original
        original = current


@POSIX
def test_limited_environment_sibling_imports_noise_and_fresh_process(source, monkeypatch, capsys):
    monkeypatch.setenv("BLUEFOLD_TEST_SECRET", "PRIVATE_DATA")
    monkeypatch.setenv("OPENAI_API_KEY", "PRIVATE_DATA")
    source.with_name("helper.py").write_text('label = "response"\n')
    source.write_text("""import os, sys
from pathlib import Path
import helper
from .helper import label
assert helper.label == label
print("PRIVATE_DATA")
os.write(1, b"PRIVATE_DATA")
assert __name__ != "__main__"
async def run_agent(task: str):
    assert len(sys.argv) == 1
    assert not sys.stdin.read()
    assert not {"OPENAI_API_KEY", "BLUEFOLD_HOME", "BLUEFOLD_TEST_SECRET"} & os.environ.keys()
    assert Path.home().samefile(Path.cwd())
    assert not Path("previous").exists()
    Path("previous").touch()
    return {helper.label: task, "inputTokens": 2, "outputTokens": 3, "costUsd": 0.01}
""")
    task = 'Š\n"$(echo bad)"'
    for _ in range(2):
        result = agent_callable.run(str(source.parents[1]), "src/agent.py", "run_agent", task)
        assert 0 < result.pop("durationMs") < workflow_runner.TIMEOUT * 1000
        assert result == dict(response=task, inputTokens=2, outputTokens=3, costUsd=0.01)
    assert not (source.parent / "__pycache__").exists()
    assert capsys.readouterr() == ("", "")


@POSIX
def test_each_execution_reads_the_current_entry_without_using_bytecode(source):
    for value in ("before", "after!"):
        source.write_text(f'def answer(task): return "{value}"\n')
        result = agent_callable.run(str(source.parent), source.name, "answer", "test")
        assert result == dict(response=value, durationMs=result["durationMs"])


@POSIX
def test_sibling_imports_ignore_preexisting_bytecode(source):
    helper = source.with_name("helper.py")
    helper.write_text('value = "before"')
    info = helper.stat()
    cache = Path(py_compile.compile(str(helper), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP))
    helper.write_text('value = "after!"')
    os.utime(helper, ns=(info.st_atime_ns, info.st_mtime_ns))
    source.write_text("import helper\ndef answer(task): return helper.value\n")
    python = source.parent / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    result = agent_callable.run(str(source.parent), source.name, "answer", "test")
    assert result["response"] == "after!" and cache.exists()


@POSIX
@pytest.mark.parametrize("statement", [
    "raise ValueError('PRIVATE_DATA')", "return ' '", "return 'X' * 140000",
    "return {'response': 'ok', 'verdict': 'pass'}", "return {'response': 'ok', 'costUsd': -1}",
    "return {'response': 'ok', 'durationMs': 5}", "return {'response': 'ok', 'logs': 'PRIVATE_DATA'}",
])
def test_errors_do_not_expose_input_exceptions_or_untrusted_fields(source, statement):
    source.write_text(f'def answer(task): {statement}\n')
    with pytest.raises(Problem) as exc:
        agent_callable.run(str(source.parent), source.name, "answer", "PRIVATE_DATA")
    assert "PRIVATE_DATA" not in json.dumps(exc.value.as_dict())


@POSIX
def test_cancellation_and_timeout(source, monkeypatch):
    source.write_text("import time\ndef answer(task): time.sleep(20)\n")
    checks = 0

    def stop():
        nonlocal checks
        checks += 1
        if checks >= 3:
            raise tasks.Cancelled

    monkeypatch.setattr(workflow_runner, "TIMEOUT", 1)
    with pytest.raises(tasks.Cancelled):
        agent_callable.run(str(source.parent), source.name, "answer", "test", check=stop)
    monkeypatch.setattr(workflow_runner, "TIMEOUT", .1)
    with pytest.raises(Problem, match="timed out"):
        agent_callable.run(str(source.parent), source.name, "answer", "test")


@POSIX
def test_refuse_unsafe_or_changed_entry_before_launch(source, monkeypatch):
    monkeypatch.setattr(workflow_runner, "_execute", lambda *args: pytest.fail("unexpected launch"))
    source.write_text("def answer(task): pass\n")
    source.with_name("link.py").symlink_to(source)
    source.with_suffix(".txt").write_text(source.read_text())
    for entry, fn in [("../src/agent.py", "answer"), (str(source), "answer"), ("link.py", "answer"),
                      ("agent.txt", "answer"), ("agent.py", "missing")]:
        with pytest.raises(Problem):
            agent_callable.run(str(source.parent), entry, fn, "test")


def test_windows_requires_wsl(source, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem, match="WSL"):
        agent_callable.run(str(source.parent), source.name, "answer", "test")
