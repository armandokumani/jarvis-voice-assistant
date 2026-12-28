import pytest

from jarvis.app import GOODBYE
from jarvis.ears import JUST_WAKE, wake_phrase


@pytest.mark.parametrize("text", [
    "Jarvis.", "Hey, Jarvis.", "Wake up, Jarvis.", "Wake up Jarvis!", "Good evening, Jarvis.", "Good morning Jarvis",
    "Jarvis, open Chrome.", "Jarvis, what's the weather?", "What time is it, Jarvis?", "You there, Jarvis?",
    "Good evening.", "Wake up.", "I'm home.", "Hello Jarvis",
])
def test_wakes(text):
    assert wake_phrase(text)


@pytest.mark.parametrize("text", [
    "Travis and Jarvis went to the market on Saturday.", "Good evening everyone, welcome to the show.",
    "I watched Iron Man and Jarvis was great.", "Hey, how are you?", "What time is it?", "",
])
def test_does_not_wake(text):
    assert not wake_phrase(text)


@pytest.mark.parametrize("text,just", [
    ("Jarvis", True), ("Hey, Jarvis", True), ("Wake up, Jarvis", True), ("Jarvis, wake up", True),
    ("You there, Jarvis", True), ("Wake up", True),
    ("Good evening, Jarvis", False), ("Jarvis, open Chrome", False), ("I'm home", False),
])
def test_just_wake_or_request(text, just):
    assert bool(JUST_WAKE.match(text)) == just


def test_good_night_does_not_start_a_conversation():
    assert GOODBYE.match("Good night, Jarvis.")


@pytest.mark.parametrize("text", ["You can leave.", "You may go now.", "Go away.", "See you later, Jarvis.", "Leave.",
                                  "Later.", "That's all, thanks.", "Goodbye Jarvis", "OK Jarvis, go to sleep."])
def test_goodbyes(text):
    assert GOODBYE.match(text)


@pytest.mark.parametrize("text", ["Leave the volume at 30.", "Later today remind me to call mum.", "Goodness, that's loud.",
                                  "Seeing double", "See your tasks for today.", "Open Netflix."])
def test_not_goodbyes(text):
    assert not GOODBYE.match(text)
