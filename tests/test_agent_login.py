"""Browser sign-in using a disposable Claude CLI. No browser, network or user profile."""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from bluefold import agent_accounts, agent_login, agents, api, choices, platforms
from bluefold.engine import Problem

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Local agents run in WSL on Windows")

# Record the command and which test directory the CLI received. Credentials and
# authorization URLs printed by the CLI must never appear in a response.
CLI = """
import json, os, sys, time
from pathlib import Path
home = Path.home()
with (home / "calls").open("a") as log:
    print(json.dumps([sys.argv[1:], os.getenv("CLAUDE_CONFIG_DIR"), "ANTHROPIC_API_KEY" in os.environ, "CLAUDECODE" in os.environ]), file=log)
if sys.argv[1:] == ["auth", "login"]:
    print("https://example.invalid/?code=private-authorization")
    print("private-authorization", file=sys.stderr)
    while not (home / "finish").exists():
        time.sleep(0.01)
    sys.exit(int((home / "finish").read_text() or "0"))
if sys.argv[1:] == ["auth", "status", "--json"]:
    print(json.dumps(dict(loggedIn=True, authMethod="claude.ai", email="private@example.invalid")))
    sys.exit(0)
sys.exit(3)
"""


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / ".bluefold"))
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-only")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    fake = tmp_path / "claude"
    fake.write_text(f"#!{sys.executable}\n" + CLI)
    fake.chmod(0o700)
    monkeypatch.setattr(agent_login, "_current", None)
    monkeypatch.setattr(agent_login, "_VERIFY_DELAYS", (0, 0.01, 0.02))
    try:
        yield tmp_path
    finally:
        agent_login.shutdown()


def wait_for(check):
    until = time.monotonic() + 6
    while time.monotonic() < until:
        if value := check():
            return value
        time.sleep(0.02)
    pytest.fail("Timed out waiting for the test Claude CLI")


def ended(login):
    def check():
        result = api.agent_login_status(login["id"])
        assert set(result) == {"id", "account", "state", "message"}
        assert "private" not in json.dumps(result)
        return result if result["state"] not in {"waiting", "verifying"} else None

    return wait_for(check)


def commands(folder):
    return [json.loads(row) for row in (folder / "calls").read_text().splitlines()]


def test_named_sign_in_is_isolated_and_does_not_switch_the_active_profile(cli, monkeypatch):
    account = api.add_agent_account("claude", "Work")["accounts"][-1]["id"]
    profile = agent_accounts.get("claude", account)
    forgotten = []
    monkeypatch.setattr(choices, "forget", lambda agent: forgotten.append(agents.active_profile(agent).id))
    with ThreadPoolExecutor(4) as pool:
        attempts = list(pool.map(lambda _: api.start_agent_login("claude", account), range(4)))
    login = attempts[0]
    assert login["state"] == "waiting" and all(a == login for a in attempts)
    assert agent_login.pending(profile)
    with pytest.raises(Problem, match="Finish or cancel"):
        api.start_agent_login("claude", "default")
    with pytest.raises(Problem, match="Finish or cancel"):
        api.forget_agent_account("claude", account)
    (cli / "finish").write_text("0")
    assert ended(login)["state"] == "done"
    assert commands(cli) == [
        [["auth", "login"], profile.directory, False, False],
        [["auth", "status", "--json"], profile.directory, False, False],
    ]
    assert not agent_login.pending(profile)
    assert forgotten == [account]
    assert agent_accounts.current("claude").id == "default"
    assert "CLAUDE_CONFIG_DIR" not in os.environ and os.environ["CLAUDECODE"] == "1"


def test_login_success_needs_a_matching_confirmation_and_retries(cli, monkeypatch):
    folder = cli / "my account"
    folder.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(folder))
    (cli / "finish").write_text("0")
    results = iter([None, False, True])
    checks = []

    def confirm(path, *, fresh):
        checks.append((agents.environment()["CLAUDE_CONFIG_DIR"], fresh))
        return next(results), None

    monkeypatch.setattr(agents, "claude_account", confirm)
    assert ended(api.start_agent_login("claude", "default"))["state"] == "done"
    assert checks == [(str(folder), True)] * 3
    assert commands(cli)[0] == [["auth", "login"], str(folder), True, False]
    monkeypatch.setattr(agents, "claude_account", lambda path, fresh: (None, None))
    assert ended(api.start_agent_login("claude", "default"))["state"] == "failed"


def test_cancel_and_timeout_stop_only_the_current_login(cli, monkeypatch):
    login = api.start_agent_login("claude", "default")
    wait_for(lambda: (cli / "calls").exists())
    with pytest.raises(Problem):
        api.cancel_agent_login("stale")
    api.cancel_agent_login(login["id"])
    assert ended(login)["state"] == "cancelled"
    monkeypatch.setattr(agent_login, "_TIMEOUT", 0.1)
    second = api.start_agent_login("claude", "default")
    with pytest.raises(Problem):
        api.cancel_agent_login(login["id"])
    assert "timed out" in ended(second)["message"]
    assert all(args == ["auth", "login"] for args, *_ in commands(cli))


def test_failure_does_not_return_provider_output_or_confuse_an_old_session_with_success(cli):
    (cli / "finish").write_text("1")
    login = api.start_agent_login("claude", "default")
    assert ended(login)["state"] == "failed"
    assert len(commands(cli)) == 1
    (cli / "finish").unlink()
    retry = api.start_agent_login("claude", "default")
    agent_login.shutdown()
    assert ended(retry)["state"] == "cancelled"


def test_reject_invalid_profile_provider_and_platform_before_spawning(cli, monkeypatch):
    for agent, account in [("codex", "default"), ("claude", "../untrusted"), ("claude", None)]:
        with pytest.raises(Problem):
            api.start_agent_login(agent, account)
    row = api.add_agent_account("claude", "Lab")["accounts"][-1]
    Path(agent_accounts.get("claude", row["id"]).directory).rmdir()
    with pytest.raises(Problem, match="unavailable"):
        api.start_agent_login("claude", row["id"])
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem, match="WSL"):
        api.start_agent_login("claude", "default")
    monkeypatch.setattr(platforms, "WINDOWS", False)
    (cli / "claude").unlink()
    with pytest.raises(Problem, match="Install Claude Code"):
        api.start_agent_login("claude", "default")
    assert not (cli / "calls").exists()
