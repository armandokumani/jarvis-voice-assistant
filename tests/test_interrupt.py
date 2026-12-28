"""Telling the user apart from Jarvis's own echo. Transcripts are real Whisper output from the echo simulation."""

import pytest

from jarvis.app import HUSH
from jarvis.ears import is_interruption

SAYING = ("Today in Athens it will be overcast, with a high of 13 and a low of 6 degrees. There is no chance of "
          "rain, so you can leave the umbrella at home, sir. Shall I read the rest of the briefing?")


@pytest.mark.parametrize("echo", ["Today in Athos.", "I'll have a cast with a high of the.",
                                  "In Athens, it will be over count.", "Today in Athlete.",
                                  "rain so you can leave the umbrella", "With a high of 13."])
def test_misheard_echo_is_not_an_interruption(echo):
    assert is_interruption(echo, SAYING) is None


@pytest.mark.parametrize("user", ["No wait, open Chrome for me instead.", "open Chrome for me",
                                  "Hey, can you open Spotify?"])
def test_other_words_are_the_user_talking(user):
    assert is_interruption(user, SAYING) is not None


def test_stop_words_interrupt_at_once():
    assert is_interruption("Stop.", SAYING) == "hush"
    assert is_interruption("okay wait", SAYING) == "hush"


def test_stop_word_that_jarvis_is_saying_is_echo():
    assert is_interruption("please wait", "Please wait while I check, sir.") is None


@pytest.mark.parametrize("text,hush", [("Stop.", True), ("okay stop", True), ("never mind", True),
                                       ("stop the music", False), ("wait for me at six", False)])
def test_hush_phrases(text, hush):
    assert bool(HUSH.match(text)) == hush
