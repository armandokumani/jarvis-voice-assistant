import pytest

from jarvis.router import normalize, route


@pytest.mark.parametrize("text,tool,args", [
    ("Set the volume to 40.", "set_volume", {"level": 40}),
    ("volume to 75 please", "set_volume", {"level": 75}),
    ("Volume down 20", "change_volume", {"change": -20}),
    ("turn it up a bit", "change_volume", {"change": 10}),
    ("Mute.", "mute", {"on": True}),
    ("unmute the sound", "mute", {"on": False}),
    ("Can you pause it?", "media_control", {"action": "play_pause"}),
    ("next song please", "media_control", {"action": "next"}),
    ("Skip this song.", "media_control", {"action": "next"}),
    ("go back to the previous track", "media_control", {"action": "previous"}),
    ("Jarvis, set a timer for five minutes.", "set_timer", {"minutes": 5, "seconds": 0, "label": ""}),
    ("set a 20 minute timer for pasta", "set_timer", {"minutes": 20, "seconds": 0, "label": "pasta"}),
    ("timer 90 seconds", "set_timer", {"minutes": 0, "seconds": 90, "label": ""}),
    ("set a timer for 2 hours", "set_timer", {"minutes": 120, "seconds": 0, "label": ""}),
    ("could you take a screenshot for me", "take_screenshot", {}),
    ("what's the date", "date_info", {"when": "today"}),
])
def test_exact_commands(text, tool, args):
    assert route(text) == (tool, args)


@pytest.mark.parametrize("text", ["open chrome", "what's the weather", "play daft punk on youtube",
                                  "remind me to stop at the shop", "pause for a second and tell me a joke",
                                  "set the volume to 40 and open spotify"])
def test_everything_else_goes_to_the_model(text):
    assert route(text) is None


def test_time_and_repeat_and_help():
    assert route("what time is it").startswith("It's ")
    assert route("say that again", last_reply="Volume set, sir.") == "Volume set, sir."
    assert "open apps" in route("what can you do")


def test_normalize_strips_politeness():
    assert normalize("Hey Jarvis, could you please mute, thanks.") == "mute"


def test_copy_that_copies_the_last_reply():
    assert route("copy that", last_reply="That's 391, sir.") == ("copy_to_clipboard", {"text": "That's 391, sir."})
    assert route("copy that").startswith("There's nothing")
