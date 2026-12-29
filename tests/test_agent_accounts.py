"""Local account directory selection. No CLI, credential store or online service is used."""

import json
import os
import shlex
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier

import pytest

from bluefold import agent_accounts as accounts
from bluefold.engine import Problem


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / ".bluefold"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(name, raising=False)


def _add(name="Lab", agent="claude", directory=None):
    row = accounts.add(agent, name, directory)["accounts"][-1]
    return accounts.get(agent, row["id"])


@pytest.mark.parametrize("agent, variable, login", [("codex", "CODEX_HOME", "codex login"), ("claude", "CLAUDE_CONFIG_DIR", "claude auth login")])
def test_default_is_inherited_and_never_starts_a_cli(tmp_path, monkeypatch, agent, variable, login):
    default = accounts.current(agent)
    assert default.id == "default" and default.cache_key == agent
    env = {"ANTHROPIC_API_KEY": "secret", "CODEX_API_KEY": "secret"}
    assert default.environment(env) == env
    monkeypatch.setenv(variable, str(tmp_path / "an existing login"))
    custom = accounts.current(agent)
    assert custom.cache_key != default.cache_key and str(tmp_path) not in custom.cache_key
    state = accounts.listing(agent)
    assert not state["autoSwitch"] and state["active"] == "default"
    assert state["accounts"] == [dict(id="default", name="Default", signIn=login, cooldownUntil=None, managed=False)]
    assert not (tmp_path / ".bluefold").exists()


@pytest.mark.parametrize("agent, variable, overrides", [
    ("claude", "CLAUDE_CONFIG_DIR", ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK"]),
    ("codex", "CODEX_HOME", ["OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY", "CODEX_AUTH_TOKEN"]),
])
def test_created_profiles_are_isolated_and_never_deleted(tmp_path, agent, variable, overrides):
    profile = _add(agent=agent)
    root = Path(profile.directory)
    assert root.is_dir() and not root.is_relative_to(tmp_path / ".bluefold")
    assert profile.managed and profile.cache_key == f"{agent}:{profile.id}"
    assert accounts.current(agent).id == "default"
    initial = {key: "hidden" for key in overrides}
    initial.update(PATH="/usr/bin", **{variable: "/another/account"})
    assert profile.environment(initial) == {"PATH": "/usr/bin", variable: str(root)}
    assert initial[variable] == "/another/account" and variable not in os.environ
    login = shlex.split(profile.sign_in)
    assert login[:2] == ["env", f"{variable}={root}"]
    if agent == "codex":
        assert (root / "config.toml").read_text().strip() == 'cli_auth_credentials_store="file"'
        assert login[2:] == profile.command(["codex", "login"])
        assert login[2:] == ["codex", "--config", 'cli_auth_credentials_store="file"', "login"]
    else:
        assert login[2:] == ["claude", "auth", "login"]
    assert accounts.select(agent, profile.id)["active"] == profile.id
    assert accounts.current(agent).id == profile.id
    sentinel = root / "settings.sample"
    sentinel.write_text("never-read-this-sample", encoding="utf-8")
    with pytest.raises(Problem):
        accounts.forget(agent, profile.id)
    accounts.select(agent, "default")
    accounts.forget(agent, profile.id)
    assert sentinel.read_text() == "never-read-this-sample"
    assert _add(agent=agent).id != profile.id
    with pytest.raises(Problem):
        accounts.get(agent, profile.id)
    assert "never-read-this-sample" not in json.dumps(accounts.listing(agent))
    saved = tmp_path / ".bluefold" / f"{agent}-accounts.json"
    assert "never-read-this-sample" not in saved.read_text() and "hidden" not in saved.read_text()
    if os.name == "posix":
        assert root.stat().st_mode & 0o777 == 0o700
        assert saved.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(os.name == "nt", reason="The desktop runs agents in WSL")
def test_user_directory_uses_one_quoted_shell_argument_without_touching_its_contents(tmp_path):
    path = tmp_path / "Claude's work $(echo sample); exit 42"
    path.mkdir()
    profile = _add(directory=f"~/{path.name}")
    assert not profile.managed
    assert shlex.split(profile.sign_in) == ["env", f"CLAUDE_CONFIG_DIR={path}", "claude", "auth", "login"]
    assert not list(path.iterdir())
    with pytest.raises(Problem, match="already uses"):
        _add("Alias", directory=str(path))
    path.rmdir()
    with pytest.raises(Problem, match="unavailable"):
        accounts.select("claude", profile.id)
    assert accounts.current("claude").id == "default"
    accounts.forget("claude", profile.id)
    assert not path.exists()


def test_reject_invalid_settings_and_duplicate_profiles(tmp_path):
    for name in (None, 1, "  ", "a\nb", "a" * 61, "default"):
        with pytest.raises(Problem):
            _add(name)
    for directory in (str(tmp_path / "nonexistent"), "relative", 42, "~/../", str(tmp_path / ".bluefold")):
        with pytest.raises(Problem):
            _add(directory=directory)
    assert not (tmp_path / "nonexistent").exists()
    (tmp_path / ".claude").mkdir()
    with pytest.raises(Problem):
        _add(directory="~/.claude")
    _add()
    with pytest.raises(Problem):
        _add(" LAB ")
    with pytest.raises(Problem):
        accounts.forget("claude", "default")
    with pytest.raises(Problem):
        accounts.set_auto("claude", 1)
    for value in ("../escape", "my-cli", {}, None):
        with pytest.raises(Problem):
            accounts.listing(value)
        with pytest.raises(Problem):
            accounts.select("claude", value)
    broken = tmp_path / ".bluefold" / "claude-accounts.json"
    broken.write_text('{"active": "missing"}')
    with pytest.raises(Problem, match="Could not read"):
        accounts.add("claude", "Lab")
    assert broken.read_text() == '{"active": "missing"}'
    assert accounts.current("codex").id == "default"


def test_rotation_is_opt_in_and_skips_unavailable_and_recently_limited_profiles(monkeypatch):
    now = 1_700_000_000
    monkeypatch.setattr(accounts.time, "time", lambda: now)
    first, second, third = _add(), _add("Personal"), _add("Work")
    assert accounts.rotate(accounts.current("claude"), lambda _: pytest.fail("opt-in required")) is None
    accounts.set_auto("claude", True)
    visited = []

    def eligible(profile):
        visited.append(profile.id)
        return profile.id == second.id

    until = datetime.fromtimestamp(now + 60, UTC).isoformat()
    chosen = accounts.rotate(accounts.current("claude"), eligible, reset=until)
    assert chosen.id == second.id and visited == [first.id, second.id]
    assert accounts.current("claude") == chosen
    assert accounts.listing("claude")["accounts"][0]["cooldownUntil"] == until
    assert accounts.rotate(chosen, lambda p: True, exclude={first.id, third.id}) is None
    assert accounts.current("claude").id == chosen.id
    assert accounts.current("codex").id == "default"
    now += 60
    assert accounts.listing("claude")["accounts"][0]["cooldownUntil"] is None
    assert accounts.rotate(accounts.current("claude"), lambda p: True, exclude={third.id}).id == "default"


@pytest.mark.parametrize("reset, seconds", [(None, 300), ("invalid", 300), (-1, 300), (float("inf"), 300), (10**50, 604800)])
def test_cooldown_is_bounded(monkeypatch, reset, seconds):
    monkeypatch.setattr(accounts.time, "time", lambda: 1_700_000_000)
    _add()
    accounts.set_auto("claude", True)
    accounts.rotate(accounts.current("claude"), lambda p: True, reset=reset)
    until = accounts.listing("claude")["accounts"][0]["cooldownUntil"]
    assert datetime.fromisoformat(until).timestamp() == 1_700_000_000 + seconds


def test_inflight_probe_never_overrides_a_later_choice_even_if_switching_back():
    first, second = _add(), _add("Other")
    accounts.set_auto("claude", True)
    original = accounts.current("claude")

    def probe(candidate):
        assert candidate.id == first.id
        accounts.select("claude", second.id)
        accounts.select("claude", "default")
        return True

    assert accounts.rotate(original, probe) is None
    assert accounts.current("claude").id == "default"
    assert accounts.rotate(original, lambda _: pytest.fail("stale request")) is None
    assert accounts.listing("claude")["accounts"][0]["cooldownUntil"] is None


def test_forgetting_the_last_alternate_resets_opt_in():
    first = _add()
    accounts.set_auto("claude", True)
    assert not accounts.forget("claude", first.id)["autoSwitch"]
    with pytest.raises(Problem, match="Add another account"):
        accounts.set_auto("claude", True)
    _add("Later")
    assert not accounts.listing("claude")["autoSwitch"]


def test_rotation_skips_a_duplicate_after_default_environment_changes(monkeypatch):
    duplicate = _add()
    other = _add("Work")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", duplicate.directory)
    accounts.set_auto("claude", True)
    assert accounts.rotate(accounts.current("claude"), lambda p: True).id == other.id


def test_two_simultaneous_limits_choose_only_once():
    first = _add()
    _add("Other")
    accounts.set_auto("claude", True)
    original = accounts.current("claude")
    ready = Barrier(2, timeout=5)

    def probe(_):
        ready.wait()
        return True

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: accounts.rotate(original, probe), range(2)))
    assert results.count(None) == 1 and accounts.current("claude").id == first.id
