"""Precision eval: does each spoken command reach the right tool with the right arguments?

Runs the real brain (Ollama) with every tool replaced by a recorder, so nothing happens on the PC.
    uv run python evals/commands.py            # all cases
    uv run python evals/commands.py volume     # only cases containing "volume"
Results are appended to evals/RESULTS.md.
"""

import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from jarvis import brain as B
from jarvis import config
from jarvis.tools import info


def has(key, *words):
    return lambda a: all(w in str(a.get(key, "")).lower() for w in words)


def num(key, check):
    def f(a):
        try:
            return check(float(a.get(key)))
        except (TypeError, ValueError):
            return False
    return f


def calc(expected):
    return lambda a: info.calculate(a.get("expression", "")) == f"That's {expected}."


def anyof(*checks):
    return lambda a: any(c(a) for c in checks)


ok = lambda a: True  # noqa: E731

CASES = [
    # apps, folders, sites
    ("open chrome", "open_app", has("name", "chrome")),
    ("open google chrome for me please", "open_app", has("name", "chrome")),
    ("launch spotify", "open_app", has("name", "spotify")),
    ("open my downloads folder", "open_folder", has("name", "download")),
    ("open the stegi rentals project folder", "open_folder", has("name", "stegi")),
    ("open youtube", "open_website", has("site", "youtube")),
    ("go to github.com", "open_website", has("site", "github")),
    # sound and media
    ("set the volume to 40", "set_volume", num("level", lambda v: v == 40)),
    ("turn the volume up a bit", "change_volume", num("change", lambda v: v > 0)),
    ("volume down 20", "change_volume", num("change", lambda v: v == -20)),
    ("mute", "mute", lambda a: a.get("on") in (True, "true", "True")),
    ("unmute the sound", "mute", lambda a: a.get("on") in (False, "false", "False")),
    ("pause the music", "media_control", has("action", "play_pause")),
    ("skip this song", "media_control", has("action", "next")),
    ("go back to the previous track", "media_control", has("action", "previous")),
    # system
    ("how's my battery", "system_status", ok),
    ("what's eating my memory", "top_processes", anyof(has("by", "memory"), lambda a: "by" not in a)),
    ("which apps are using the most cpu", "top_processes", has("by", "cpu")),
    ("lock my computer", "lock_pc", ok),
    ("close spotify", "close_app", has("name", "spotify")),
    ("take a screenshot", "take_screenshot", ok),
    ("set the brightness to 60", "set_brightness", num("level", lambda v: v == 60)),
    ("make the screen dimmer", "change_brightness", num("change", lambda v: v < 0)),
    ("what's on my clipboard", "read_clipboard", ok),
    ("show me the desktop", "show_desktop", ok),
    ("put the computer to sleep", "sleep_pc", ok),
    ("shut down the pc", "shutdown_pc", ok),
    ("find my cv", "find_file", has("name", "cv")),
    ("where's my latest download", "latest_download", ok),
    ("play lofi hip hop on youtube", "play_on_youtube", has("query", "lofi")),
    ("search spotify for daft punk", "search_spotify", has("query", "daft punk")),
    # memory, notes, tasks
    ("remember that my bike lock code is 4521", "remember", has("fact", "4521")),
    ("note: buy a new charger", "add_note", has("text", "charger")),
    ("add a task to submit the VR report on friday", "add_task",
     lambda a: "vr report" in a.get("task", "").lower() and "friday" in a.get("due", "").lower()),
    ("what's due this week", "list_tasks", has("period", "week")),
    ("mark the VR report as done", "complete_task", has("task", "vr")),
    ("what did I note today", "read_daily_note", anyof(has("day", "today"), lambda a: "day" not in a)),
    ("search my notes for thesis", "search_notes", has("query", "thesis")),
    # time
    ("set a timer for 10 minutes", "set_timer", num("minutes", lambda v: v == 10)),
    ("set a 90 second timer", "set_timer",
     lambda a: float(a.get("seconds", 0) or 0) + 60 * float(a.get("minutes", 0) or 0) == 90),
    ("remind me to call mum at 6pm", "set_reminder",
     lambda a: "mum" in a.get("text", "").lower() and "6" in a.get("when", "")),
    ("what reminders do I have", "list_reminders", ok),
    ("cancel the pasta timer", "cancel_reminder", has("what", "pasta")),
    ("start a focus session", "start_focus", ok),
    ("how many days until january 15", "days_until", has("when", "january 15")),
    # weather, maths, money, news
    ("what's the weather tomorrow", "weather", has("day", "tomorrow")),
    ("will it rain on saturday", "weather", has("day", "saturday")),
    ("what's 17 times 23", "calculate", calc("391")),
    ("what's 15 percent of 240", "calculate", calc("36")),
    ("convert 100 euros to dollars", "convert_currency",
     lambda a: float(a.get("amount", 0)) == 100 and "eur" in str(a.get("from_currency", "")).lower()),
    ("what's the news", "news_headlines", ok),
    ("any tech news today", "news_headlines", has("topic", "tech")),
    # dev, web, mail, briefing
    ("do any of my projects have uncommitted changes", "git_status", ok),
    ("search the web for the best budget laptops", "web_search", has("query", "laptop")),
    ("any new emails", "check_email", ok),
    ("good morning jarvis", "morning_briefing", ok),
    # natural phrasing of the exact (router) commands
    ("next song please", "media_control", has("action", "next")),
    ("can you pause it", "media_control", has("action", "play_pause")),
    ("jarvis set a timer for five minutes", "set_timer", num("minutes", lambda v: v == 5)),
    ("set a 20 minute timer for pasta", "set_timer", lambda a: a["minutes"] == 20 and a["label"] == "pasta"),
    ("turn it up", "change_volume", num("change", lambda v: v > 0)),
    ("volume to 75 please", "set_volume", num("level", lambda v: v == 75)),
    ("what's the date", "date_info", ok),
    ("could you take a screenshot for me", "take_screenshot", ok),
    ("why is my laptop so slow", "top_processes", ok),
    ("is my laptop charging", "system_status", ok),
    ("open notepad", "open_app", has("name", "notepad")),
    ("remind me in 20 minutes to check the oven", "set_reminder",
     lambda a: "oven" in a.get("text", "").lower() and "20" in a.get("when", "")),
    ("what's the square root of 144", "calculate", calc("12")),
    ("how much is 50 pounds in euros", "convert_currency", lambda a: float(a.get("amount", 0)) == 50),
]


def main(filter_: str = ""):
    config.VAULT = Path(tempfile.mkdtemp())
    B.LOGS = Path(tempfile.mkdtemp())
    b = B.Brain()
    b.warm_up()
    calls: list[tuple[str, dict]] = []
    # Record instead of running. The real functions stay in TOOLS: Ollama builds each tool's schema from them.
    b.run_tool = lambda name, args: calls.append((name, args)) or f"Done ({name})."
    rows, passed, t_all = [], 0, time.time()
    cases = [c for c in CASES if filter_ in c[0]]
    for text, want, check in cases:
        calls.clear()
        b.pending, b.history = None, []  # each case on its own
        t = time.time()
        reply = b.handle(text)
        el = time.time() - t
        if b.pending:  # confirm-tier tools wait for "confirm": asking is the right outcome
            calls.append(b.pending)
        got = [c for c in calls if c[0] == want]
        good = bool(got) and check(got[0][1])
        passed += good
        rows.append((good, text, want, calls[:2], el, reply))
        print(f"{'PASS' if good else 'FAIL'} {el:4.1f}s  {text!r:52} -> {[(n, a) for n, a in calls[:2]]}"
              + ("" if good else f"   reply: {reply[:70]!r}"))
    total = time.time() - t_all
    summary = f"{passed}/{len(cases)} correct ({100 * passed / len(cases):.0f}%), {total / len(cases):.1f}s per command"
    print(summary)
    with open(Path(__file__).with_name("RESULTS.md"), "a", encoding="utf-8") as f:
        f.write(f"\n## {datetime.now():%Y-%m-%d %H:%M} {filter_ or 'all'}: {summary}\n\n")
        for good, text, want, got, el, reply in rows:
            if not good:
                f.write(f"- FAIL `{text}` wanted `{want}`, got `{got}`\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
