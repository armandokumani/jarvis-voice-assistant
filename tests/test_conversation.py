"""The conversation loop with fake ears: what reopens the window and what ends the conversation."""

import numpy as np

from jarvis import app


class FakeEars:
    def __init__(self, said):
        self.said = list(said)

    def record_command(self, **_):
        return np.zeros(1600, np.int16) if self.said else None  # None = silence, the conversation times out

    def transcribe(self, audio):
        return self.said.pop(0)

    def listen_while_speaking(self, mouth):
        return None

    def wait_for_wake(self, stop=None):
        return None


class FakeCore:
    def __init__(self, said):
        self.ears, self.mouth = FakeEars(said), type("M", (), {"speaking": False})()
        self.shown, self.answered, self.spoken, self.resting = 0, [], [], "idle"

    def show(self):
        self.shown += 1

    def set_status(self, s):
        pass

    def add(self, who, text):
        pass

    def respond(self, text):
        self.answered.append(text)

    def speak(self, text):
        self.spoken.append(text)


def run(said):
    core = FakeCore(said)
    app.chime = lambda up=True: None
    app.conversation(core)
    return core


def test_calling_jarvis_mid_conversation_reopens_the_window():
    # the real session from the log: the window was closed, then "Hey Jarvis" did nothing
    core = run(["Open Netflix now.", "Hey Jarvis.", "Wake up Jarvis"])
    assert core.shown == 2
    assert core.answered == ["Open Netflix now.", "Hey Jarvis.", "Wake up Jarvis"]


def test_plain_talk_does_not_pop_the_window_up():
    assert run(["Open Netflix now.", "What's the weather?"]).shown == 0


def test_you_can_leave_ends_the_conversation():
    core = run(["Open Netflix now.", "You can leave.", "This is never heard."])
    assert core.answered == ["Open Netflix now."]
    assert core.spoken and core.spoken[0] in app.FAREWELLS
