"""Selecting an agent is a local preference, independent of a project or a running job."""

import json

import pytest

from bluefold import agents, api


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path))
    return tmp_path / "agent-preference.json"


def test_preference_does_not_probe_accounts(settings, monkeypatch):
    def no_calls(*args, **kwargs):
        pytest.fail("Saving a preference cannot ask a provider or inspect an account")

    for name in ["listing", "look", "ask", "text_of"]:
        monkeypatch.setattr(agents, name, no_calls)
    assert api.agent_preference() is None
    for agent in ["codex", "claude"]:
        saved = api.set_agent_preference(agent)
        assert (saved["agent"], saved["model"], saved["effort"]) == (agent, None, None)
        assert json.loads(settings.read_text()) == api.agent_preference() == saved
    assert api.set_agent_preference(None) is None
    assert api.agent_preference() is None and not settings.exists()


def test_missing_provider_is_not_replaced_by_another_agent(settings):
    custom = settings.parent / "agents.json"
    custom.write_text(json.dumps({"work": {"name": "Work server", "address": "http://localhost:9999/v1", "key": "KEY_NAME"}}))
    api.set_agent_preference("work", "test-model:8b")
    custom.unlink()
    assert api.agent_preference() == {"agent": "work", "model": "test-model:8b", "effort": None, "earlier": {"work": {"model": "test-model:8b", "effort": None}}}
    with pytest.raises(api.Problem):
        api.set_agent_preference("work", "missing")
    assert "KEY_NAME" not in settings.read_text()
    api.set_agent_preference("codex")
    assert api.agent_preference()["model"] is None


def test_each_agent_keeps_its_own_model(settings):
    api.set_agent_preference("claude", "claude-small-1", "low")
    api.set_agent_preference("codex", "gpt-9", "high")
    saved = api.set_agent_preference("codex", "gpt-8")
    assert (saved["model"], saved["effort"]) == ("gpt-8", None)
    assert saved["earlier"] == {"claude": {"model": "claude-small-1", "effort": "low"}, "codex": {"model": "gpt-8", "effort": None}}
    assert api.agent_preference() == saved


def test_a_choice_of_an_earlier_version(settings):
    settings.write_text('{"agent": "claude", "model": "opus"}')
    assert api.agent_preference() == {"agent": "claude", "model": "opus", "effort": None, "earlier": {}}
    # What cannot be read about another agent does not take the choice away.
    settings.write_text(json.dumps({"agent": "claude", "model": "opus", "effort": "low", "earlier": {"codex": "gpt-9", "cursor": {"model": 5}, "claude": {"model": "opus", "effort": "low"}}}))
    saved = api.agent_preference()
    assert saved["effort"] == "low" and saved["earlier"] == {"claude": {"model": "opus", "effort": "low"}}
    settings.write_text('{"agent": "claude", "model": "opus", "earlier": []}')
    assert api.agent_preference()["earlier"] == {}


@pytest.mark.parametrize(("agent", "model", "effort"), [
    ("fixed", None, None), ("", None, None), ("unknown", None, None), ("codex", "-option", None), ("claude", "a\nb", None), ([], None, None), (None, "model", None),
    ("claude", None, "ultra"), ("claude", None, ["low"]), ("cursor", "auto", "low"), (None, None, "low"),
])  # fmt: skip
def test_invalid_choice_preserves_default(settings, agent, model, effort):
    first = api.set_agent_preference("codex")
    with pytest.raises(api.Problem):
        api.set_agent_preference(agent, model, effort)
    assert api.agent_preference() == first


def test_damaged_setting_does_not_block_startup(settings):
    settings.write_text("broken")
    assert api.agent_preference() is None
    settings.write_text('{"agent":"bad\\nname"}')
    assert api.agent_preference() is None
    api.set_agent_preference("claude")
    assert api.agent_preference()["agent"] == "claude"
