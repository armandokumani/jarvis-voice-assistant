"""The command-center window: a pywebview window over ui/index.html, fed real data by `Api`.

The page polls `Api.state()` once a second and `Api.pulse()` ten times a second (mic meter, status).
Slow sources (GPU, Ollama, network, weather, vault files) are refreshed by a background thread.
"""

import json
import os
import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import date, datetime
from pathlib import Path

import httpx
import psutil

from . import claude
from .config import CFG, LOGS
from .tools import TOOLS, mail, vault
from .tools.daily import SCHED, WMO, forecast

UI = Path(__file__).parent / "ui" / "index.html"

# The Commands page: every group of tools, with phrases that work. Clicking a phrase runs it.
COMMANDS = [
    ("Apps & web", "open", ["open_app", "open_folder", "open_website", "close_app", "google_search"],
     ["Open Chrome", "Open my downloads folder", "Open YouTube", "Close Spotify", "Google the best budget laptops"]),
    ("Sound & music", "sound", ["set_volume", "change_volume", "mute", "media_control", "play_on_youtube", "search_spotify"],
     ["Volume to 40", "Turn it up", "Mute", "Next song", "Pause", "Play lofi hip hop on YouTube", "Search Spotify for Daft Punk"]),
    ("Screen & PC", "screen", ["take_screenshot", "set_brightness", "change_brightness", "show_desktop",
                               "read_clipboard", "copy_to_clipboard", "system_status", "top_processes"],
     ["Take a screenshot", "Brightness to 60", "Make the screen dimmer", "Show the desktop",
      "What's on my clipboard?", "How's my battery?", "What's using my RAM?"]),
    ("Power", "power", ["lock_pc", "sleep_pc", "restart_pc", "shutdown_pc", "cancel_shutdown"],
     ["Lock the computer", "Put the computer to sleep", "Shut down the PC", "Cancel the shutdown"]),
    ("Files", "files", ["find_file", "open_found_file", "latest_download"],
     ["Find my CV", "Open the second one", "Where's my latest download?"]),
    ("Memory & notes", "memory", ["remember", "forget", "add_note", "read_daily_note", "search_notes"],
     ["Remember that my thesis checkpoint is December 18", "Note: buy a new charger", "What did I note today?",
      "Search my notes for thesis", "Forget my bike code"]),
    ("Tasks", "tasks", ["add_task", "list_tasks", "complete_task"],
     ["Add a task to submit the VR report on Friday", "What's due this week?", "Mark the VR report as done"]),
    ("Time", "time", ["set_timer", "set_reminder", "list_reminders", "cancel_reminder", "start_focus",
                      "days_until", "date_info"],
     ["Set a timer for 10 minutes", "Remind me to call mum at 6pm", "Start a focus session",
      "How many days until January 15?", "What's the date?", "What time is it?"]),
    ("Weather & news", "weather", ["weather", "news_headlines", "morning_briefing"],
     ["What's the weather tomorrow?", "Will it rain on Saturday?", "What's the news?", "Any tech news?", "Good morning"]),
    ("Maths & money", "math", ["calculate", "convert_currency"],
     ["What's 17 times 23?", "What's 15 percent of 240?", "Convert 100 euros to dollars"]),
    ("Web & Claude", "web", ["web_search", "ask_claude"],
     ["Who won the last Champions League final?", "Search the web for budget laptops",
      "Ask Claude what the newest commit in stegi-rentals does"]),
    ("Projects", "dev", ["git_status"], ["Do any of my projects have uncommitted changes?", "Git status of stegi"]),
    ("Gmail", "mail", ["check_email", "read_email"], ["Any new emails?", "Did my professor email me?", "Read me the first one"]),
    ("Conversation", "talk", [], ["Say that again", "What can you do?", "That's all", "Stop"]),
]
CATEGORIES = {name: tools for name, _, tools, _ in COMMANDS}
CATEGORY_OF = {tool: cat for cat, tools in CATEGORIES.items() for tool in tools}


def tool_calls(limit: int = 200) -> list[dict]:
    p = LOGS / "tools.jsonl"
    if not p.exists():
        return []
    with open(p, "rb") as f:
        f.seek(max(0, p.stat().st_size - 120_000))
        lines = f.read().decode("utf-8", "ignore").splitlines()[1:]
    out = []
    for line in lines[-limit:]:
        try:
            c = json.loads(line)
        except ValueError:
            continue
        c["category"] = CATEGORY_OF.get(c["tool"], "Other")
        out.append(c)
    return out


class Core:
    """Shared live state between the voice loop, the tray and the dashboard."""

    def __init__(self):
        self.status = "starting"
        self.resting = "idle"  # what the status returns to after speaking: "idle" or "conversation"
        self.convo: deque[dict] = deque(maxlen=60)
        self.ears = self.mouth = self.brain = None
        self.on_status = lambda s: None
        self.show = lambda: None  # brings the window up; set once the window exists
        self.brain_lock = threading.Lock()
        self.started = time.time()
        self.last_signal = time.time()

    def set_status(self, s: str):
        self.status = s
        self.on_status(s)

    def add(self, who: str, text: str):
        self.convo.append({"who": who, "text": text, "t": datetime.now().strftime("%H:%M")})

    def speak(self, text: str, actions: list | None = None):
        self.add("jarvis", text)
        if actions:
            self.convo[-1]["actions"] = actions
        self.mouth.say(text)

    def respond(self, text: str):
        """Handle one request, from voice or typed, and speak the reply."""
        self.add("you", text)
        self.set_status("thinking")
        with self.brain_lock:
            try:
                reply = self.brain.handle(text, say=self.speak)
            except Exception:
                reply = "Something went wrong on my end, sir."
            actions = [{"tool": c["tool"], "args": c["args"]} for c in self.brain.turn_calls]
        self.speak(reply, actions)
        return reply


class Api:
    """Methods the page can call as `pywebview.api.<name>()`."""

    def __init__(self, core: Core):
        self._core = core
        self._slow: dict = {}
        self._window = None
        threading.Thread(target=self._refresh_loop, daemon=True, name="dashboard").start()

    # -- calls from the page --

    def pulse(self) -> dict:
        c = self._core
        level = c.ears.level if c.ears else 0.0
        if level > 0.004:
            c.last_signal = time.time()
        muted = bool(c.ears and c.ears.muted)
        return {"level": level, "out": c.mouth.level if c.mouth else 0.0,
                "status": "muted" if muted else c.status, "muted": muted,
                "mic_ok": c.ears is not None and time.time() - c.last_signal < 15}

    def state(self) -> dict:
        c = self._core
        bat = psutil.sensors_battery()
        return {
            **self._slow,
            "convo": list(c.convo),
            "ram": psutil.virtual_memory().percent,
            "battery": {"percent": round(bat.percent), "plugged": bat.power_plugged} if bat else None,
            "uptime": int(time.time() - c.started),
            "user": CFG.get("user", {}).get("name", ""),
        }

    def commands(self) -> list[dict]:
        return [{"name": n, "icon": i, "tools": len(t), "examples": e} for n, i, t, e in COMMANDS]

    def complete_task(self, text: str) -> str:
        return vault.complete_task(text)

    def forget(self, fact: str) -> str:
        return vault.forget(fact)

    def send(self, text: str):
        text = (text or "").strip()
        if text and self._core.brain:
            threading.Thread(target=self._core.respond, args=(text,), daemon=True).start()

    def talk(self):
        if self._core.ears:
            self._core.mouth.interrupt()
            self._core.ears.hotkey.set()

    def set_muted(self, on: bool):
        if self._core.ears:
            self._core.ears.muted = bool(on)
            self._core.set_status(self._core.status)

    def open_vault(self):
        os.startfile(vault.vault())

    def hide(self):
        if self._window:
            self._window.hide()

    # -- background refresh of slow sources --

    def _refresh_loop(self):
        tick = 0
        while True:
            try:
                # Sampled here: psutil keeps the previous sample per thread, and each page call runs on a new thread.
                self._slow["cpu"] = psutil.cpu_percent(None)
                self._slow.update(self._files())
                if tick % 3 == 0:
                    self._slow.update(self._machine())
                if tick % 30 == 0:
                    self._slow.update(self._weather())
                    self._slow["unread"] = mail.unread_count()  # None when Gmail isn't connected
            except Exception:
                pass
            tick += 1
            time.sleep(2)

    def _files(self) -> dict:
        today = date.today()
        tasks = vault.read_tasks()
        open_ = [t for t in tasks if not t["done"]]
        memory = [l[2:] for l in vault.memory_text().splitlines() if l.startswith("- ")]
        calls = tool_calls()
        calls_today = [x for x in calls if x["t"].startswith(today.isoformat())]
        now = time.time()
        usage = {}
        for cat in CATEGORIES:
            mine = [x for x in calls_today if x["category"] == cat]
            last = datetime.fromisoformat(mine[-1]["t"]).timestamp() if mine else 0
            usage[cat] = {"count": len(mine), "active": now - last < 90, "last": mine[-1]["t"][11:16] if mine else ""}
        with SCHED.lock:
            reminders = sorted(SCHED.items, key=lambda i: i["due"])
        return {
            "tasks": [{"text": t["text"], "due": t["due"].isoformat() if t["due"] else None,
                       "overdue": bool(t["due"] and t["due"] < today), "done": t["done"]} for t in tasks],
            "open_tasks": len(open_),
            "overdue": sum(1 for t in open_ if t["due"] and t["due"] < today),
            "memory": memory,
            "feed": calls[-40:][::-1],
            "calls_today": len(calls_today),
            "usage": usage,
            "reminders": [{"text": r["text"], "kind": r["kind"], "due": r["due"]} for r in reminders],
            "tools": len(TOOLS),
        }

    def _machine(self) -> dict:
        out = {"disk": psutil.disk_usage("C:\\").percent}
        try:
            smi = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                 timeout=5, creationflags=0x08000000).stdout.strip().split(", ")
            out["gpu"] = {"util": int(smi[0]), "used": int(smi[1]), "total": int(smi[2])}
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            out["gpu"] = None
        model = CFG["brain"]["model"]
        try:
            ps = httpx.get("http://127.0.0.1:11434/api/ps", timeout=2).json().get("models", [])
            out["ollama"] = {"up": True, "loaded": any(m["name"] == model for m in ps)}
        except (httpx.HTTPError, ValueError):
            out["ollama"] = {"up": False, "loaded": False}
        out["claude"] = ("blocked" if os.environ.get("ANTHROPIC_API_KEY")
                         else "linked" if shutil.which("claude") else "missing")
        out["online"] = claude.online("1.1.1.1", 53, timeout=2)
        out["models"] = {"brain": model, "stt": CFG["voice"]["stt_model"], "voice": CFG["voice"]["voice"],
                         "wake": CFG["voice"]["wake_threshold"]}
        return out

    def _weather(self) -> dict:
        try:
            c = forecast()["current"]
            return {"weather": {"place": CFG["weather"]["place"], "temp": round(c["temperature_2m"]),
                                "desc": WMO.get(c["weather_code"], "unsettled")}}
        except (httpx.HTTPError, KeyError):
            return {"weather": {"place": CFG["weather"]["place"], "temp": None, "desc": "unavailable"}}


def open_window(api: Api, hidden: bool = False):
    import webview

    window = webview.create_window("Jarvis", url=str(UI), js_api=api, width=1440, height=900, hidden=hidden,
                                   maximized=True, min_size=(960, 600), background_color="#030a16")
    api._window = window

    def on_closing():
        window.hide()  # closing the window keeps Jarvis running in the tray
        return False

    window.events.closing += on_closing
    return window


def show(window):
    """Show the window and put it in front. Windows doesn't let a background app take the focus,
    so the window would only flash in the taskbar; joining the foreground app's input lets it through."""
    import ctypes
    from ctypes import wintypes

    window.show()
    window.maximize()
    user32, pid = ctypes.windll.user32, os.getpid()
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        owner, title = wintypes.DWORD(), ctypes.create_unicode_buffer(32)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        user32.GetWindowTextW(hwnd, title, 32)
        if owner.value == pid and title.value == "Jarvis" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    for _ in range(10):  # the window can take a moment to become visible
        user32.EnumWindows(each, 0)
        if found:
            break
        time.sleep(0.1)
    for hwnd in found:
        front = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(front, me, True)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(front, me, False)
