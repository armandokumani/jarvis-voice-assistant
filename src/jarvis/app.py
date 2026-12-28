"""The voice loop behind the dashboard window and tray icon.

"hey jarvis" starts a conversation. After each reply Jarvis keeps listening, so you can just keep talking.
It goes back to sleep when you say something like "that's all" or "goodbye", or after
`follow_up_seconds` of silence (0 = only when you tell it to).
"""

import logging
import os
import random
import re
import socket
import threading
from datetime import datetime

import keyboard
import numpy as np
import sounddevice as sd
from winotify import Notification

from .brain import Brain
from .config import CFG
from .dashboard import Api, Core, open_window, show
from .ears import JUST_WAKE, Ears, wake_phrase
from .mouth import Mouth
from .tools.daily import SCHED
from .tray import Tray

log = logging.getLogger("jarvis.app")

GOODBYE = re.compile(r"^\W*(ok(ay)?|thanks?( you)?|cheers)?\W*(jarvis\W*)?(that'?s (all|it|everything)|that will be all|"
                     r"goodbye|good night|bye( bye)?|go to sleep|stop listening|dismissed|nothing else|we'?re done|"
                     r"i'?m done|you (can|may) (go|leave)|go away|see you\b|(leave|later)( now)?\W*$)", re.I)
FAREWELLS = ["Very good, sir.", "As you wish, sir.", "I'll be here if you need me, sir.", "Goodbye, sir."]
# Said over Jarvis to make it be quiet: it stops and says nothing.
HUSH = re.compile(r"^\W*(ok(ay)?\W*)?(stop|quiet|shush|shut up|enough|that'?s enough|wait|hold on|never ?mind|cancel)\W*$", re.I)
# Whisper sometimes "hears" these in noise.
PHANTOMS = {"", "you", "thank you", "thanks for watching", "thank you for watching", "bye-bye"}


def chime(up: bool = True):
    """Short two-note tone: rising = "I'm listening", falling = "going to sleep"."""
    sr = 24000
    t = np.linspace(0, 0.11, int(sr * 0.11), False)
    a, b = (660, 880) if up else (660, 440)
    tone = np.concatenate([np.sin(2 * np.pi * a * t), np.sin(2 * np.pi * b * t)]) * 0.22
    fade = np.minimum(1, np.minimum(np.arange(tone.size), np.arange(tone.size)[::-1]) / 300)
    sd.play((tone * fade).astype(np.float32), sr)


def toast(msg: str):
    try:
        Notification(app_id="Jarvis", title="Jarvis", msg=msg).show()
    except Exception:
        log.exception("toast failed")


def conversation(core: Core, text: str | None = None):
    """One conversation, from the wake word until goodbye or silence.
    `text`: what was already said with the wake phrase ("good evening jarvis"), answered first."""
    ears, mouth = core.ears, core.mouth
    follow_up = CFG["voice"]["follow_up_seconds"] or None
    first, cut_in = True, None
    core.resting = "conversation"
    try:
        while True:
            if text is None:
                core.set_status("listening" if first or cut_in else "conversation")
                audio = ears.record_command(wait_start=6.0 if first else follow_up, prefix=cut_in)
                cut_in = None
                if audio is None:
                    if not first:
                        chime(up=False)
                    return
                core.set_status("thinking")
                text = ears.transcribe(audio)
                if text.lower().strip(" .!?,") in PHANTOMS:
                    if first:
                        return
                    text = None
                    continue
                if HUSH.match(text):
                    first, text = False, None
                    continue  # they only wanted it to stop talking
            if wake_phrase(text):
                core.show()  # the window was closed mid-conversation and they called Jarvis again
            if not first and GOODBYE.match(text) and len(text.split()) <= 7:
                core.add("you", text)
                core.speak(random.choice(FAREWELLS))
                ears.wait_for_wake(stop=lambda: not mouth.speaking)
                return
            log.info("heard %r", text)
            core.respond(text)
            # While it answers, you can cut in: just start talking (or say "hey jarvis", or press the hotkey).
            heard = ears.listen_while_speaking(mouth)
            if heard is not None:
                mouth.interrupt()
                if heard == "wake":
                    core.show()
                    chime()
                else:
                    cut_in = heard  # keep what they've said so far and record the rest
            first, text = False, None
    finally:
        core.resting = "idle"
        core.set_status("idle")


def voice_loop(core: Core):
    core.mouth = Mouth(on_state=lambda speaking: core.set_status("speaking" if speaking else core.resting))
    core.brain = Brain()
    core.brain.warm_up()
    core.ears = Ears()
    keyboard.add_hotkey(CFG["voice"]["hotkey"], lambda: (core.mouth.interrupt(), core.ears.hotkey.set()))

    def announce(msg: str):
        toast(msg)
        core.speak(msg)

    SCHED.on_fire = announce
    SCHED.start()
    core.set_status("idle")
    log.info("ready")
    while True:
        how = core.ears.wait_for_wake()
        if how == "phrase" and GOODBYE.match(core.ears.wake_text):
            continue  # "good night jarvis" while it's already asleep
        core.mouth.interrupt()
        core.show()  # Jarvis waits hidden in the tray; waking it brings the dashboard up
        said = None
        if how == "clap":
            on_clap(core)
        elif how == "phrase" and not JUST_WAKE.match(core.ears.wake_text.strip(" .,!?")):
            said = core.ears.wake_text  # "good evening jarvis", "jarvis, open chrome": answer it right away
        else:
            chime()
        conversation(core, said)


def on_clap(core: Core):
    """Double clap: greet, and open the [clap] startup apps and sites."""
    hour = datetime.now().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    opened = []
    for name in CFG.get("clap", {}).get("open", []):
        tool = "open_website" if name.lower() in CFG["sites"] or "." in name else "open_app"
        core.brain.run_tool(tool, {"site" if tool == "open_website" else "name": name})
        opened.append(name)
    extra = f" Opening {', '.join(opened)}." if opened else ""
    core.speak(f"Good {part}, sir. All systems online.{extra}")
    core.ears.wait_for_wake(stop=lambda: not core.mouth.speaking)  # let it finish, so it doesn't hear itself


SINGLE_PORT = 47811  # a second launch connects here and asks the running Jarvis to show its window


def run(hidden: bool = False):
    import webview

    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", SINGLE_PORT))
    except OSError:
        socket.create_connection(("127.0.0.1", SINGLE_PORT), timeout=2).close()
        return
    lock.listen()

    core = Core()
    core.resting = "idle"
    api = Api(core)
    window = open_window(api, hidden=hidden)
    core.show = lambda: show(window)

    def set_muted(on: bool):
        if core.ears:
            core.ears.muted = on
            core.set_status(core.status)

    tray = Tray(is_muted=lambda: bool(core.ears and core.ears.muted), set_muted=set_muted,
                on_open=lambda: core.show(), on_quit=lambda: os._exit(0))
    core.on_status = tray.set
    tray.start()

    def show_on_request():
        while True:
            lock.accept()[0].close()
            core.show()

    threading.Thread(target=show_on_request, daemon=True, name="single-instance").start()
    threading.Thread(target=_guard(voice_loop), args=(core,), daemon=True, name="voice").start()
    webview.start()  # must run on the main thread; returns only if the window is destroyed
    os._exit(0)


def _guard(fn):
    def wrapped(*args):
        try:
            fn(*args)
        except Exception:
            log.exception("voice loop crashed")
            toast("Jarvis crashed. See logs/jarvis.log.")
            os._exit(1)
    return wrapped
