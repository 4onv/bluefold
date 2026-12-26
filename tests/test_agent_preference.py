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
        expected = dict(agent=agent, model=None)
        assert api.set_agent_preference(agent) == expected
        assert json.loads(settings.read_text()) == api.agent_preference() == expected
    assert api.set_agent_preference(None) is None
    assert api.agent_preference() is None and not settings.exists()


def test_missing_provider_is_not_replaced_by_another_agent(settings):
    custom = settings.parent / "agents.json"
    custom.write_text(json.dumps({"work": {"name": "Work server", "address": "http://localhost:9999/v1", "key": "KEY_NAME"}}))
    api.set_agent_preference("work", "test-model:8b")
    custom.unlink()
    assert api.agent_preference() == {"agent": "work", "model": "test-model:8b"}
    with pytest.raises(api.Problem):
        api.set_agent_preference("work", "missing")
    assert "KEY_NAME" not in settings.read_text()
    api.set_agent_preference("codex")
    assert api.agent_preference()["model"] is None


@pytest.mark.parametrize(("agent", "model"), [("fixed", None), ("", None), ("unknown", None), ("codex", "-option"), ("claude", "a\nb"), ([], None), (None, "model")])
def test_invalid_choice_preserves_default(settings, agent, model):
    first = api.set_agent_preference("codex")
    with pytest.raises(api.Problem):
        api.set_agent_preference(agent, model)
    assert api.agent_preference() == first


def test_damaged_setting_does_not_block_startup(settings):
    settings.write_text("broken")
    assert api.agent_preference() is None
    settings.write_text('{"agent":"bad\\nname"}')
    assert api.agent_preference() is None
    api.set_agent_preference("claude")
    assert api.agent_preference()["agent"] == "claude"
