"""Safety tiers and fast paths, with Ollama replaced by a scripted fake."""

import threading
from types import SimpleNamespace as NS

import pytest

from jarvis import brain as brain_mod
from jarvis import claude
from jarvis.tools import TOOLS


def call(tool_name, **args):
    return NS(function=NS(name=tool_name, arguments=args))


class FakeOllama:
    ResponseError = RuntimeError

    def __init__(self, *turns):
        self.turns = list(turns)  # each turn: list of tool calls, or a final text

    def chat(self, **kw):
        t = self.turns.pop(0)
        if isinstance(t, str):
            return NS(message=NS(content=t, tool_calls=None))
        return NS(message=NS(content="", tool_calls=t))


@pytest.fixture
def brain(monkeypatch):
    b = brain_mod.Brain()
    b.ran = []
    for name, t in TOOLS.items():  # record calls instead of really locking the PC etc.
        monkeypatch.setattr(t, "fn", lambda _n=name, **a: b.ran.append((_n, a)) or f"{_n} ok")
    return b


def use(monkeypatch, *turns):
    monkeypatch.setattr(brain_mod, "ollama", FakeOllama(*turns))


def test_confirm_tier_tool_is_not_run_without_confirm(brain, monkeypatch):
    use(monkeypatch, [call("lock_pc")])
    reply = brain.handle("lock the computer")
    assert "confirm" in reply.lower()
    assert brain.ran == []


def test_confirm_runs_the_pending_tool(brain, monkeypatch):
    use(monkeypatch, [call("close_app", name="spotify")])
    brain.handle("close spotify")
    brain.handle("confirm")
    assert brain.ran == [("close_app", {"name": "spotify"})]


def test_no_cancels_the_pending_tool(brain, monkeypatch):
    use(monkeypatch, [call("lock_pc")])
    brain.handle("lock it")
    assert "won't" in brain.handle("no")
    assert brain.ran == []


def test_other_request_drops_the_pending_tool(brain, monkeypatch):
    use(monkeypatch, [call("lock_pc")], "Why did the robot cross the road?", "Confirm what, sir?")
    brain.handle("lock it")
    brain.handle("tell me a joke")
    brain.handle("confirm")  # too late, nothing is pending any more
    assert brain.ran == []


def test_safe_tool_runs_and_reply_is_cleaned(brain, monkeypatch):
    use(monkeypatch, [call("system_status")], "**Battery** is fine, sir. See https://x.y")
    reply = brain.handle("hey jarvis, how's my battery")
    assert brain.ran == [("system_status", {})]
    assert reply == "Battery is fine, sir. See"


def test_direct_tool_result_is_spoken_without_a_second_model_call(brain, monkeypatch):
    use(monkeypatch, [call("set_volume", level=30)])  # a second chat call would fail: no more turns
    monkeypatch.setattr(TOOLS["set_volume"], "fn", lambda **a: "Volume set to 30 percent.")
    assert brain.handle("volume to 30") == "Volume set to 30 percent, sir."


def test_ask_claude_bypasses_the_local_model(brain, monkeypatch):
    use(monkeypatch)  # any Ollama call would fail: no scripted turns
    monkeypatch.setattr(claude, "ask_claude", lambda req: f"claude says {req}")
    said = []
    reply = brain.handle("ask Claude what the newest commit in stegi does", say=said.append)
    assert reply.startswith("Asking Claude")
    for t in threading.enumerate():
        if t.name == "claude":
            t.join(2)
    assert said == ["claude says what the newest commit in stegi does"]


def test_claude_refuses_when_api_key_is_set(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(claude.subprocess, "run", lambda *a, **k: pytest.fail("claude must not run"))
    assert "bill" in claude.ask_claude("anything")


def test_claude_offline_says_unreachable(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(claude, "online", lambda: False)
    monkeypatch.setattr(claude.subprocess, "run", lambda *a, **k: pytest.fail("claude must not run"))
    assert "unreachable" in claude.ask_claude("anything")
