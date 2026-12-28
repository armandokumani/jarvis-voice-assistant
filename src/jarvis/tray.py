"""Feature 8: system tray icon and Windows startup shortcut."""

import os
import subprocess
import sys
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

from .config import ROOT

COLORS = {"starting": "#5b6b7a", "idle": "#5b6b7a", "conversation": "#2f9be0", "listening": "#2f9be0",
          "thinking": "#e0a82f", "speaking": "#3cc47c", "muted": "#c0392b"}
STARTUP_LINK = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Jarvis.lnk"


def icon_image(state: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=COLORS.get(state, COLORS["idle"]))
    d.ellipse((22, 22, 42, 42), fill="white")
    return img


class Tray:
    def __init__(self, is_muted, set_muted, on_open, on_quit):
        self.state = "starting"
        self.is_muted = is_muted
        menu = pystray.Menu(
            pystray.MenuItem("Open dashboard", lambda: on_open(), default=True),
            pystray.MenuItem(lambda _: f"Jarvis: {self.state}", None, enabled=False),
            pystray.MenuItem("Mute microphone", lambda: set_muted(not is_muted()), checked=lambda _: is_muted()),
            pystray.MenuItem("Quit", lambda: (self.icon.stop(), on_quit())),
        )
        self.icon = pystray.Icon("jarvis", icon_image("starting"), "Jarvis", menu)

    def set(self, state: str):
        self.state = "muted" if self.is_muted() else state
        self.icon.icon = icon_image(self.state)
        self.icon.title = f"Jarvis: {self.state}"

    def start(self):
        self.icon.run_detached()
        self.icon.visible = True


def install_startup(remove: bool = False) -> str:
    if remove:
        STARTUP_LINK.unlink(missing_ok=True)
        return "Removed Jarvis from startup."
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    ps = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{STARTUP_LINK}');"
          f"$s.TargetPath = '{pythonw}'; $s.Arguments = '-m jarvis --hidden'; $s.WorkingDirectory = '{ROOT}';"
          f"$s.Description = 'Jarvis voice assistant'; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    return f"Jarvis will start at login, in the tray ({STARTUP_LINK})."
