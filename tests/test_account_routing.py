"""Exercise the public account calls, the model/usage cache and the CLI process boundary together."""

import json
import os
import sys
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from bluefold import agents, api, choices
from bluefold.engine import Problem

from .test_choices import CLAUDE, CODEX, say

# Only record the profile name for prompts. A status or usage call never counts as a prompt.
FAKE = """
import json, os, pathlib, sys
name = pathlib.Path(sys.argv[0]).name
root = pathlib.Path(sys.argv[0]).parent
var, key = ("CLAUDE_CONFIG_DIR", "ANTHROPIC_API_KEY") if name == "claude" else ("CODEX_HOME", "OPENAI_API_KEY")
account = pathlib.Path(os.environ[var]).name
args = sys.argv[1:]
if account != "Main":
    assert key not in os.environ
    if name == "codex":
        assert args[:2] == ["--config", 'cli_auth_credentials_store="file"']
        args = args[2:]
if args == ["--version"]:
    print("1.2.3")
elif args[:2] == ["auth", "status"]:
    ok = account != "Offline"
    print(json.dumps(dict(loggedIn=ok, authMethod="claude.ai" if ok else "none", email="confidential@example.com")))
    sys.exit(0 if ok else 1)
elif args == ["login", "status"]:
    print("Not logged in" if account == "Offline" else "Logged in using ChatGPT")
elif args in (["features", "list"], ["exec", "--help"]):
    pass
elif args == ["app-server"] or "--input-format" in args:
    (root / "usage-profile").write_text(account)
    data = json.loads((root / "said.json").read_text())
    for line in sys.stdin:
        message = json.loads(line)
        i = str(message.get("id", message.get("request_id")))
        if i in data:
            print(json.dumps(data[i]), flush=True)
else:
    with (root / "requests").open("a") as log:
        log.write(account + "\\n")
    if (root / "limited").exists():
        print((root / "limited").read_text() or "You've hit your usage limit.", file=sys.stderr)
        sys.exit(1)
    if name == "codex":
        pathlib.Path(args[args.index("--output-last-message") + 1]).write_text('{"ready":true}')
        print('{"type":"turn.completed"}')
    else:
        print('{"type":"result","structured_output":{"ready":true}}')
"""


@pytest.fixture
def local(tmp_path, monkeypatch):
    for folder in ("Main", "Work", "Offline"):
        (tmp_path / folder).mkdir()
    for agent in ("claude", "codex"):
        path = tmp_path / agent
        path.write_text(f"#!{sys.executable}\n" + FAKE)
        path.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "bluefold"))
    for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.setenv(key, str(tmp_path / "Main"))
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(key, "stand-in")
    return tmp_path


def add(root, agent, name="Work"):
    return api.add_agent_account(agent, name, directory=str(root / name))["accounts"][-1]["id"]


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_switch_routes_discovery_usage_and_requests_together(local, agent):
    say(local, **(CLAUDE if agent == "claude" else CODEX))
    work = add(local, agent)
    offline = add(local, agent, "Offline")
    assert all(x["signedIn"] is None for x in api.agent_accounts(agent)["accounts"])
    status = api.agent_accounts(agent, refresh=True)
    assert [x["signedIn"] for x in status["accounts"]] == [True, True, False]
    assert "confidential" not in json.dumps(status)
    original = api.agent_choices(agent, "all")
    assert (local / "usage-profile").read_text() == "Main"
    assert api.switch_agent_account(agent, work)["active"] == work
    assert api.agents(agent)[0]["profile"]["id"] == work
    assert api.agent_choices(agent) is None and agent not in choices.kept()
    special = api.agent_choices(agent, "all")
    assert special["models"] and (local / "usage-profile").read_text() == "Work"
    assert agents.ask(agent, "Test", agents.HELLO)["answer"]["ready"]
    assert (local / "requests").read_text().splitlines() == ["Work"]
    api.switch_agent_account(agent, "default")
    api.forget_agent_account(agent, offline)
    state = api.forget_agent_account(agent, work)
    assert [row["id"] for row in state["accounts"]] == ["default"]
    assert api.agent_choices(agent) == original and len(choices._stored()) == 1
    assert os.environ["CLAUDE_CONFIG_DIR"] == os.environ["CODEX_HOME"] == str(local / "Main")


def test_only_account_wide_limits_with_a_future_reset_rotate(local):
    add(local, "claude", "Offline")
    work = add(local, "claude")
    api.set_agent_auto_switch("claude", True)
    response = deepcopy(CLAUDE)
    windows = response["usage"]["response"]["response"]["rate_limits"]["limits"]
    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    windows[2]["resets_at"] = future  # 100% of one model
    windows.append(dict(kind="weekly_scoped", percent=100, resets_at=future, scope=dict(model=dict(display_name="Unlisted"))))
    windows[1].update(percent=99.99, resets_at=future)  # display rounding must never trigger a switch
    windows[0]["percent"] = 100  # expired window
    windows[0]["resets_at"] = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    say(local, **response)
    assert api.agent_choices("claude", "all")["usage"]
    assert api.agent_accounts("claude")["active"] == "default"
    windows[0]["resets_at"] = future
    say(local, **response)
    with pytest.raises(Problem) as error:
        api.agent_choices("claude", "usage")
    assert error.value.code == "account_changed"
    assert api.agent_accounts("claude")["active"] == work
    assert api.agent_choices("claude") is None and not (local / "requests").exists()


@pytest.mark.parametrize("auto", [False, True])
def test_a_refused_request_is_not_replayed_on_another_account(local, auto):
    work = add(local, "claude")
    say(local, **CLAUDE)
    api.set_agent_auto_switch("claude", auto)
    (local / "limited").touch()
    with pytest.raises(Problem) as error:
        agents.ask("claude", "First", agents.HELLO)
    assert error.value.code == "agent_limit"
    assert (local / "requests").read_text().splitlines() == ["Main"]
    assert api.agent_accounts("claude")["active"] == (work if auto else "default")
    (local / "limited").unlink()
    agents.ask("claude", "Second", agents.HELLO)
    assert (local / "requests").read_text().splitlines() == ["Main", "Work" if auto else "Main"]


@pytest.mark.parametrize("message", ["Failed to read quota. Connection timed out.", "429 Too many requests", "Rate limit service unavailable"])
def test_transient_errors_do_not_switch_accounts(local, message):
    add(local, "claude")
    api.set_agent_auto_switch("claude", True)
    (local / "limited").write_text(message)
    with pytest.raises(Problem) as error:
        agents.ask("claude", "First", agents.HELLO)
    assert error.value.code != "agent_limit"
    assert api.agent_accounts("claude")["active"] == "default"


def test_manual_switch_during_usage_refresh_never_shows_the_old_plan(local, monkeypatch):
    work = add(local, "claude")
    say(local, **CLAUDE)
    original = choices.ASK["claude"]

    def in_flight(*args):
        api.switch_agent_account("claude", work)
        return original(*args)

    monkeypatch.setitem(choices.ASK, "claude", in_flight)
    with pytest.raises(Problem) as error:
        api.agent_choices("claude", "all")
    assert error.value.code == "account_changed"
    assert (local / "usage-profile").read_text() == "Main"
    assert api.agent_choices("claude") is None
