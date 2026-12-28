"""Feature 8: system tray icon and Windows startup shortcut."""

import os
import subprocess
import sys
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

from .config import ROOT, VAULT

COLORS = {"idle": "#5b6b7a", "listening": "#2f9be0", "thinking": "#e0a82f", "speaking": "#3cc47c", "muted": "#c0392b"}
STARTUP_LINK = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Jarvis.lnk"


def icon_image(state: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=COLORS[state])
    d.ellipse((22, 22, 42, 42), fill="white")
    return img


class Tray:
    def __init__(self, on_mute, on_quit):
        self.state = "idle"
        self.muted = False
        self.on_mute, self.on_quit = on_mute, on_quit
        menu = pystray.Menu(
            pystray.MenuItem(lambda _: f"Jarvis: {self.state}", None, enabled=False),
            pystray.MenuItem("Mute microphone", self._toggle_mute, checked=lambda _: self.muted),
            pystray.MenuItem("Open vault folder", lambda: os.startfile(VAULT)),
            pystray.MenuItem("Quit", self._quit),
        )
        self.icon = pystray.Icon("jarvis", icon_image("idle"), "Jarvis", menu)

    def set(self, state: str):
        self.state = state
        self.icon.icon = icon_image("muted" if self.muted else state)
        self.icon.title = f"Jarvis: {'muted' if self.muted else state}"

    def _toggle_mute(self):
        self.muted = not self.muted
        self.on_mute(self.muted)
        self.set(self.state)

    def _quit(self):
        self.icon.stop()
        self.on_quit()

    def run(self, setup):
        self.icon.run(setup=lambda icon: (setattr(icon, "visible", True), setup()))


def install_startup(remove: bool = False) -> str:
    if remove:
        STARTUP_LINK.unlink(missing_ok=True)
        return "Removed Jarvis from startup."
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    ps = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{STARTUP_LINK}');"
          f"$s.TargetPath = '{pythonw}'; $s.Arguments = '-m jarvis'; $s.WorkingDirectory = '{ROOT}';"
          f"$s.Description = 'Jarvis voice assistant'; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    return f"Jarvis will start at login ({STARTUP_LINK})."
