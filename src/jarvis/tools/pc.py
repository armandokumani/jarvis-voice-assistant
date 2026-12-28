"""Feature 4: apps, folders, websites, volume, media keys, system status, lock."""

import ctypes
import difflib
import json
import os
import re
import subprocess
import webbrowser
from pathlib import Path

import psutil

from ..config import CFG, PROJECTS
from . import CONFIRM, tool

CREATE_NO_WINDOW = 0x08000000


_apps: dict[str, str] = {}


def start_apps() -> dict[str, str]:
    """Start menu entries (desktop and Store apps): lowercase name -> AppID. Cached once it's non-empty."""
    if not _apps:
        # PowerShell 5 writes in the console code page unless told otherwise; one odd character in an
        # app name used to break the whole list.
        cmd = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                             encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW).stdout
        _apps.update({a["Name"].lower(): a["AppID"] for a in json.loads(out or "[]")})
    return _apps


def _best(name: str, choices, cutoff=0.6) -> str | None:
    name = name.lower().strip()
    if name in choices:
        return name
    starts = [c for c in choices if c.startswith(name)] or [c for c in choices if f" {name}" in f" {c}"]
    if starts:
        return min(starts, key=len)
    close = difflib.get_close_matches(name, choices, n=1, cutoff=cutoff)
    return close[0] if close else None


@tool(direct=True)
def open_app(name: str) -> str:
    """Open an application by name, for example "VS Code", "Spotify" or "calculator".

    Args:
        name: The application's name as the user said it.
    """
    target = CFG.get("apps", {}).get(name.lower().strip(), name)
    apps = start_apps()
    match = _best(target, apps)
    if match:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{apps[match]}"])
        return f"Opened {match}."
    # Not in the Start menu: let Windows try the name itself (App Paths knows chrome, brave, msedge, ...).
    exe = re.sub(r"[^a-z0-9.]", "", name.lower())
    if exe and subprocess.run(["cmd", "/c", "start", "", exe], creationflags=CREATE_NO_WINDOW).returncode == 0:
        return f"Opened {name}."
    return f"No app called {name} found."


def _known_folders() -> dict[str, Path]:
    home = Path.home()
    desktop = home / "OneDrive" / "Attachments" / "Desktop"
    folders = {
        "downloads": home / "Downloads",
        "documents": home / "Documents",
        "desktop": desktop if desktop.exists() else home / "Desktop",
        "pictures": home / "Pictures",
        "music": home / "Music",
        "videos": home / "Videos",
        "projects": PROJECTS,
        "home": home,
    }
    if PROJECTS.exists():
        for p in PROJECTS.iterdir():
            if p.is_dir() and not p.name.startswith((".", "_")):
                folders.setdefault(p.name.lower(), p)
    return folders


@tool(direct=True)
def open_folder(name: str) -> str:
    """Open a folder in File Explorer: downloads, documents, desktop, pictures, projects, or one of the project folders by name.

    Args:
        name: The folder's name, for example "downloads" or "stegi-rentals".
    """
    folders = _known_folders()
    key = name.lower().replace("my ", "").replace(" folder", "").strip()
    match = _best(key, folders) or _best(key.replace(" ", "-"), folders)
    if not match:
        return f"No folder called {name} found."
    os.startfile(folders[match])
    return f"Opened the {match} folder."


@tool(direct=True)
def open_website(site: str) -> str:
    """Open a website in the browser, either a known name like "youtube" or "github", or a web address.

    Args:
        site: Site name or address.
    """
    sites = CFG.get("sites", {})
    key = site.lower().strip()
    if key in sites:
        url = sites[key]
    elif "." in key and " " not in key:
        url = key if key.startswith("http") else f"https://{key}"
    else:
        url = f"https://duckduckgo.com/?q={key}"
    webbrowser.open(url)
    return f"Opened {site}."


def _speakers():
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities.GetSpeakers()


@tool(direct=True)
def set_volume(level: int) -> str:
    """Set the master volume to a percentage.

    Args:
        level: Volume from 0 to 100.
    """
    level = max(0, min(100, int(level)))
    sp = _speakers()
    sp.EndpointVolume.SetMute(0, None)
    sp.volume_percent = level
    return f"Volume set to {level} percent."


@tool(direct=True)
def change_volume(change: int) -> str:
    """Turn the volume up or down by some percentage points.

    Args:
        change: Positive to turn up, negative to turn down, for example 10 or -10.
    """
    sp = _speakers()
    new = max(0, min(100, round(sp.volume_percent + int(change))))
    sp.volume_percent = new
    return f"Volume is now {new} percent."


@tool(direct=True)
def mute(on: bool) -> str:
    """Mute or unmute the speakers.

    Args:
        on: True to mute, False to unmute.
    """
    _speakers().EndpointVolume.SetMute(1 if on else 0, None)
    return "Muted." if on else "Unmuted."


MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
# The model doesn't always use the exact names; Windows has one key for play and pause anyway.
MEDIA_ALIASES = {"play": "play_pause", "pause": "play_pause", "resume": "play_pause", "toggle": "play_pause",
                 "unpause": "play_pause", "skip": "next", "forward": "next", "next_track": "next",
                 "back": "previous", "prev": "previous", "previous_track": "previous", "last": "previous"}


@tool(direct=True)
def media_control(action: str) -> str:
    """Control whatever music or video is playing.

    Args:
        action: One of play_pause (play, pause and resume are all this), next, previous, stop.
    """
    action = action.lower().strip().replace(" ", "_")
    vk = MEDIA_KEYS.get(MEDIA_ALIASES.get(action, action))
    if vk is None:
        return f"Unknown media action {action}."
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, 2, 0)  # key up
    return "Done."


@tool()
def system_status() -> str:
    """Report battery level and charging state, overall CPU load and memory use.
    For which programs are using the memory or CPU, use top_processes instead."""
    parts = []
    bat = psutil.sensors_battery()
    if bat:
        state = "charging" if bat.power_plugged else "on battery"
        parts.append(f"battery {bat.percent:.0f} percent, {state}")
        if not bat.power_plugged and bat.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN):
            parts.append(f"about {bat.secsleft // 3600} hours {bat.secsleft % 3600 // 60} minutes left")
    mem = psutil.virtual_memory()
    parts.append(f"CPU at {psutil.cpu_percent(interval=0.5):.0f} percent")
    parts.append(f"memory {mem.percent:.0f} percent used, {mem.available / 2**30:.1f} GB free")
    return "; ".join(parts) + "."


@tool()
def top_processes(by: str = "memory") -> str:
    """List the programs using the most memory or CPU: what's eating the RAM, why the laptop is slow.

    Args:
        by: "memory" or "cpu".
    """
    totals: dict[str, float] = {}
    procs = list(psutil.process_iter(["name", "memory_info"]))
    if by == "cpu":
        for p in procs:
            try:
                p.cpu_percent(None)
            except psutil.Error:
                pass
        psutil.cpu_percent(interval=0.5)
    for p in procs:
        try:
            name = (p.info["name"] or "?").removesuffix(".exe")
            val = p.cpu_percent(None) / psutil.cpu_count() if by == "cpu" else p.info["memory_info"].rss / 2**20
        except (psutil.Error, AttributeError):
            continue
        totals[name] = totals.get(name, 0) + val
    top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    unit = (lambda v: f"{v:.0f} percent CPU") if by == "cpu" else (lambda v: f"{v / 1024:.1f} GB" if v > 1024 else f"{v:.0f} MB")
    return "; ".join(f"{n}: {unit(v)}" for n, v in top) + "."


@tool(tier=CONFIRM, describe=lambda a: "lock the computer", direct=True)
def lock_pc() -> str:
    """Lock the computer."""
    ctypes.windll.user32.LockWorkStation()
    return "Locked."


@tool(tier=CONFIRM, describe=lambda a: f"close {a.get('name', 'that app')}", direct=True)
def close_app(name: str) -> str:
    """Close a running application. Unsaved work in it may be lost.

    Args:
        name: The application's name, for example "chrome" or "spotify".
    """
    procs = {(p.info["name"] or "").lower().removesuffix(".exe"): p.info["name"]
             for p in psutil.process_iter(["name"])}
    match = _best(name.replace(" ", ""), procs, cutoff=0.7)
    if not match:
        return f"{name} doesn't seem to be running."
    killed = 0
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower().removesuffix(".exe") == match:
            try:
                p.terminate()
                killed += 1
            except psutil.Error:
                pass
    return f"Closed {match}." if killed else f"Couldn't close {match}."
