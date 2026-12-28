"""The voice loop: wake -> listen -> transcribe -> think -> speak, running behind the tray icon."""

import logging
import os
import threading
import time

import keyboard
import numpy as np
import sounddevice as sd
from winotify import Notification

from .brain import Brain
from .config import CFG
from .ears import Ears
from .mouth import Mouth
from .tools.daily import SCHED
from .tray import Tray

log = logging.getLogger("jarvis.app")


def chime():
    """Short rising tone: "I'm listening"."""
    sr = 24000
    t = np.linspace(0, 0.12, int(sr * 0.12), False)
    tone = np.concatenate([np.sin(2 * np.pi * 660 * t), np.sin(2 * np.pi * 880 * t)]) * 0.25
    fade = np.minimum(1, np.minimum(np.arange(tone.size), np.arange(tone.size)[::-1]) / 300)
    sd.play((tone * fade).astype(np.float32), sr)


def toast(msg: str):
    try:
        Notification(app_id="Jarvis", title="Jarvis", msg=msg).show()
    except Exception:
        log.exception("toast failed")


def run():
    tray = Tray(on_mute=lambda m: setattr(ears, "muted", m), on_quit=lambda: os._exit(0))
    ears = mouth = brain = None

    def on_speaking(speaking: bool):
        tray.set("speaking" if speaking else "idle")

    def loop():
        nonlocal ears, mouth, brain
        tray.set("thinking")
        mouth = Mouth(on_state=on_speaking)
        brain = Brain()
        brain.warm_up()
        ears = Ears()
        keyboard.add_hotkey(CFG["voice"]["hotkey"], ears.hotkey.set)

        def announce(msg: str):
            toast(msg)
            mouth.say(msg)

        SCHED.on_fire = announce
        SCHED.start()
        tray.set("idle")
        log.info("ready")

        while True:
            ears.wait_for_wake()
            mouth.interrupt()  # barge-in: the wake word or hotkey cuts Jarvis off
            chime()
            tray.set("listening")
            audio = ears.record_command()
            if audio is None:
                tray.set("idle")
                continue
            tray.set("thinking")
            t = time.time()
            text = ears.transcribe(audio)
            if not text.strip(" ."):
                tray.set("idle")
                continue
            try:
                reply = brain.handle(text, say=mouth.say)
            except Exception:
                log.exception("brain failed on %r", text)
                reply = "Something went wrong on my end, sir."
            log.info("%r -> %r (%.1fs)", text, reply, time.time() - t)
            mouth.say(reply)
            if not mouth.speaking:
                tray.set("idle")

    def setup():
        threading.Thread(target=_guard(loop), daemon=True, name="voice").start()

    tray.run(setup)


def _guard(fn):
    def wrapped():
        try:
            fn()
        except Exception:
            log.exception("voice loop crashed")
            toast("Jarvis crashed. See logs/jarvis.log.")
            os._exit(1)
    return wrapped
