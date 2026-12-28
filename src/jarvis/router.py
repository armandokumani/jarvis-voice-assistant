"""Exact handling of the most common short commands, without the model.

These are matched with patterns, so they are always right and take a few milliseconds. Anything that
doesn't match exactly goes to the model as before.
"""

import re
from datetime import datetime

POLITE = re.compile(r"^(?:(?:hey |ok(?:ay)? )?jarvis[, ]+)?(?:(?:can|could|would|will) you (?:please )?|please |just |now )*"
                    r"|(?:,? (?:please|for me|now|jarvis|thanks|thank you))+[.!?]*$", re.I)


def normalize(text: str) -> str:
    t = text.strip().rstrip(".!?").strip()
    for _ in range(2):
        t = POLITE.sub("", t).strip(" ,")
    return t.lower()


def _n(word: str) -> int:
    words = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
             "fifty": 50, "sixty": 60, "ninety": 90}
    return int(word) if word.isdigit() else words[word]


UNIT = {"second": "seconds", "seconds": "seconds", "minute": "minutes", "minutes": "minutes",
        "hour": "hours", "hours": "hours"}
NUM = r"(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|fifty|sixty|ninety)"


def _timer(n: str, unit: str, label: str = "") -> tuple[str, dict]:
    value, unit = _n(n), UNIT[unit]
    minutes = value * 60 if unit == "hours" else value if unit == "minutes" else 0
    seconds = value if unit == "seconds" else 0
    return "set_timer", {"minutes": minutes, "seconds": seconds, "label": label}


RULES: list[tuple[re.Pattern, callable]] = [
    (re.compile(r"^(?:set |turn |put |change )?(?:the )?volume (?:to|at) (\d{1,3})(?: percent| %)?$"),
     lambda m: ("set_volume", {"level": int(m[1])})),
    (re.compile(r"^(?:turn )?(?:the )?volume (up|down)(?: (?:by )?(\d{1,2})(?: percent)?)?$"),
     lambda m: ("change_volume", {"change": (int(m[2] or 10)) * (1 if m[1] == "up" else -1)})),
    (re.compile(r"^turn (?:it|the volume|the sound) (up|down)(?: a (?:bit|little))?$"),
     lambda m: ("change_volume", {"change": 10 if m[1] == "up" else -10})),
    (re.compile(r"^(louder|quieter|softer)$"), lambda m: ("change_volume", {"change": 10 if m[1] == "louder" else -10})),
    (re.compile(r"^(mute|unmute)(?: the)?(?: sound| audio| volume| speakers| computer)?$"),
     lambda m: ("mute", {"on": m[1] == "mute"})),
    (re.compile(r"^(?:pause|resume|play|unpause)(?: the)?(?: music| song| video| track| playback| it)?$"),
     lambda m: ("media_control", {"action": "play_pause"})),
    (re.compile(r"^(?:skip|next)(?: this| the| to the next)?(?: song| track| one| video)?$"),
     lambda m: ("media_control", {"action": "next"})),
    (re.compile(r"^(?:previous|go back(?: to the previous)?|last|play the previous)(?: song| track| one| video)?$"),
     lambda m: ("media_control", {"action": "previous"})),
    (re.compile(rf"^(?:set |start )?(?:a |an )?timer (?:for )?{NUM} (seconds?|minutes?|hours?)(?: (?:for|called) (.+))?$"),
     lambda m: _timer(m[1], m[2], m[3] or "")),
    (re.compile(rf"^(?:set |start )?(?:a |an )?{NUM}[- ](second|minute|hour) (?:timer|countdown)(?: (?:for|called) (.+))?$"),
     lambda m: _timer(m[1], m[2], m[3] or "")),
    (re.compile(r"^(?:take|grab|capture) (?:a )?screen ?shot$"), lambda m: ("take_screenshot", {})),
    (re.compile(r"^(?:set |turn |put )?(?:the )?(?:screen )?brightness (?:to|at) (\d{1,3})(?: percent| %)?$"),
     lambda m: ("set_brightness", {"level": int(m[1])})),
    (re.compile(r"^what(?:'s| is) the date(?: today)?$|^what day is (?:it|today)$|^what(?:'s| is) today'?s date$"),
     lambda m: ("date_info", {"when": "today"})),
    (re.compile(r"^(?:show (?:me )?the desktop|minimi[sz]e (?:all|everything)(?: windows)?)$"),
     lambda m: ("show_desktop", {})),
    (re.compile(r"^cancel (?:the )?(?:shutdown|restart)$"), lambda m: ("cancel_shutdown", {})),
]

TIME = re.compile(r"^(?:what(?:'s| is) the time|what time is it|time|got the time)(?: now| right now)?$")
REPEAT = re.compile(r"^(?:say (?:that|it) again|repeat(?: that)?|what did you (?:just )?say|come again|pardon)$")
COPY = re.compile(r"^copy (?:that|it|this|what you (?:just )?said)(?: to (?:the|my) clipboard)?$")
HELP = re.compile(r"^(?:help|what can you do|what are your commands|what can i (?:say|ask)|what do you do)$")

HELP_TEXT = ("I can open apps, folders and websites, control volume, music and brightness, take screenshots, "
             "manage tasks, notes, timers and reminders, check the weather, news, maths and currency, "
             "find your files, search the web, and ask Claude for harder questions, sir. "
             "The full list is under Commands on the dashboard.")


def route(text: str, last_reply: str = "") -> tuple[str, dict] | str | None:
    """("tool", args) to run a tool, a string to say directly, or None to let the model handle it."""
    t = normalize(text)
    if TIME.match(t):
        now = datetime.now()
        return f"It's {now.hour % 12 or 12}:{now:%M} {'a.m.' if now.hour < 12 else 'p.m.'}, sir."
    if REPEAT.match(t):
        return last_reply or "I haven't said anything yet, sir."
    if HELP.match(t):
        return HELP_TEXT
    if COPY.match(t):
        return ("copy_to_clipboard", {"text": last_reply}) if last_reply else "There's nothing to copy yet, sir."
    for rx, make in RULES:
        if m := rx.match(t):
            return make(m)
    return None
