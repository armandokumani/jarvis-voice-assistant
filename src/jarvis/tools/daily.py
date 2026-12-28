"""Feature 6: timers, reminders, weather and the morning briefing.

Timers and reminders live in data/reminders.json so they survive a restart.
"""

import json
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Callable

import httpx

from ..config import CFG, DATA
from ..dates import parse_when, spoken_date
from . import tool, vault

STORE = DATA / "reminders.json"


class Scheduler:
    def __init__(self):
        self.lock = threading.Lock()
        self.items: list[dict] = json.loads(STORE.read_text()) if STORE.exists() else []
        self.on_fire: Callable[[str], None] = print  # replaced by the app with speak + toast

    def _save(self):
        STORE.write_text(json.dumps(self.items, indent=1))

    def add(self, due: datetime, text: str, kind: str) -> dict:
        item = {"id": uuid.uuid4().hex[:6], "due": due.timestamp(), "text": text, "kind": kind}
        with self.lock:
            self.items.append(item)
            self._save()
        return item

    def remove(self, item_id: str):
        with self.lock:
            self.items = [i for i in self.items if i["id"] != item_id]
            self._save()

    def due_now(self) -> list[dict]:
        now = time.time()
        with self.lock:
            fired = [i for i in self.items if i["due"] <= now]
            if fired:
                self.items = [i for i in self.items if i["due"] > now]
                self._save()
        return fired

    def run(self):
        while True:
            for item in self.due_now():
                late = time.time() - item["due"] > 120
                if item["text"] == "focus session":
                    msg = "Focus session complete, sir. Take a five minute break."
                elif item["kind"] == "timer":
                    msg = f"Sir, your {item['text']} timer is done." if item["text"] else "Sir, your timer is done."
                else:
                    msg = f"Reminder, sir: {item['text']}."
                if late:
                    msg = "While I was offline: " + msg
                self.on_fire(msg)
            time.sleep(1)

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="scheduler").start()


SCHED = Scheduler()


def _spoken_duration(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    parts = [f"{h} hour{'s' * (h != 1)}" if h else "", f"{m} minute{'s' * (m != 1)}" if m else "",
             f"{s} second{'s' * (s != 1)}" if s else ""]
    return " ".join(p for p in parts if p) or "0 seconds"


@tool(direct=True)
def set_timer(minutes: float = 0, seconds: float = 0, label: str = "") -> str:
    """Start a countdown timer.

    Args:
        minutes: Minutes on the timer.
        seconds: Extra seconds on the timer.
        label: Only if the user named the timer (for example "pasta"), otherwise empty. Never invent one.
    """
    total = int(float(minutes) * 60 + float(seconds))
    if total <= 0:
        return "The timer needs a length."
    SCHED.add(datetime.now() + timedelta(seconds=total), label.strip(), "timer")
    return f"Timer set for {_spoken_duration(total)}."


@tool(direct=True)
def set_reminder(text: str, when: str) -> str:
    """Remind the user about something at a time.

    Args:
        text: What to remind about, for example "call mum".
        when: When, as the user said it, for example "in 20 minutes", "at 6pm", "tomorrow at 9".
    """
    due = parse_when(when)
    if due is None:
        return f"I couldn't understand the time {when}."
    if due <= datetime.now():
        return f"{when} is already in the past."
    SCHED.add(due, text.strip(), "reminder")
    return f"I'll remind you {spoken_date(due.date())} at {due:%H:%M}."


@tool(direct=True)
def start_focus(minutes: float = 25, task: str = "") -> str:
    """Start a focus session (Pomodoro): a timer, and a note in today's log. Jarvis announces the break.

    Args:
        minutes: Length of the session, 25 by default.
        task: What the user said they are working on, otherwise empty. Never invent one.
    """
    total = int(float(minutes) * 60)
    if total <= 0:
        return "The session needs a length."
    SCHED.add(datetime.now() + timedelta(seconds=total), "focus session", "timer")
    vault.daily_note(f"- {datetime.now():%H:%M} Focus {int(float(minutes))} min" + (f": {task}" if task else ""))
    return f"Focus session started for {_spoken_duration(total)}. I'll tell you when it's time for a break."


@tool()
def list_reminders() -> str:
    """List pending timers and reminders."""
    with SCHED.lock:
        items = sorted(SCHED.items, key=lambda i: i["due"])
    if not items:
        return "No timers or reminders pending."
    out = []
    for i in items:
        due = datetime.fromtimestamp(i["due"])
        if i["kind"] == "timer":
            left = int(i["due"] - time.time())
            out.append(f"{i['text'] or 'a'} timer with {_spoken_duration(max(left, 0))} left")
        else:
            out.append(f"{i['text']} {spoken_date(due.date())} at {due:%H:%M}")
    return "; ".join(out) + "."


@tool(direct=True)
def cancel_reminder(what: str) -> str:
    """Cancel a pending timer or reminder.

    Args:
        what: Words from the reminder, its label, or "timer" for the most recent timer.
    """
    with SCHED.lock:
        items = list(SCHED.items)
    w = what.lower()
    match = [i for i in items if i["text"] and (i["text"].lower() in w or w in i["text"].lower())]
    if not match and "timer" in w:
        match = [i for i in items if i["kind"] == "timer"]
    if not match:
        return f"No pending reminder like {what}."
    item = match[-1]
    SCHED.remove(item["id"])
    return f"Cancelled the {item['text'] or item['kind']}."


WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
       80: "rain showers", 81: "rain showers", 82: "violent rain showers", 85: "snow showers", 86: "snow showers",
       95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


_forecast_cache: tuple[float, dict] = (0.0, {})


def forecast() -> dict:
    """Open-Meteo forecast, cached for 10 minutes (the dashboard asks often)."""
    global _forecast_cache
    if time.time() - _forecast_cache[0] < 600:
        return _forecast_cache[1]
    w = CFG["weather"]
    r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
        "latitude": w["latitude"], "longitude": w["longitude"], "timezone": "auto",
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 7,
    })
    r.raise_for_status()
    _forecast_cache = (time.time(), r.json())
    return _forecast_cache[1]


@tool(direct=True)
def weather(day: str = "today") -> str:
    """Get the weather forecast for today, tomorrow, or a day in the next week.

    Args:
        day: "now", "today", "tomorrow", or a weekday name.
    """
    w = CFG["weather"]
    data = forecast()
    if day.lower() == "now":
        c = data["current"]
        return (f"In {w['place']} it's {round(c['temperature_2m'])} degrees and {WMO.get(c['weather_code'], 'unsettled')},"
                f" wind {round(c['wind_speed_10m'])} km/h.")
    target = date.today() if day.lower() == "today" else (parse_when(day) or datetime.now()).date()
    d = data["daily"]
    days = [date.fromisoformat(x) for x in d["time"]]
    if target not in days:
        return "I only have the forecast for the next 7 days."
    i = days.index(target)
    c = data["current"]
    now = f" Right now it's {round(c['temperature_2m'])} degrees." if i == 0 else ""
    return (f"{spoken_date(target).capitalize()} in {w['place']}: {WMO.get(d['weather_code'][i], 'unsettled')}, "
            f"high {round(d['temperature_2m_max'][i])}, low {round(d['temperature_2m_min'][i])}, "
            f"{d['precipitation_probability_max'][i]} percent chance of rain.{now}")


@tool()
def morning_briefing() -> str:
    """The daily briefing: date, weather, tasks due, and today's reminders. Use for "good morning" or "brief me"."""
    now = datetime.now()
    parts = [f"It's {now:%A} the {now.day}{_suffix(now.day)} of {now:%B}, {now:%H:%M}."]
    try:
        parts.append(weather("today"))
    except httpx.HTTPError:
        parts.append("The weather service is unreachable.")
    from .mail import unread_count
    unread = unread_count()
    if unread is not None:
        parts.append(f"Unread emails in Gmail: {unread}.")
    parts.append("Tasks due today or overdue: " + vault.list_tasks("today"))
    parts.append("Rest of the week: " + vault.list_tasks("week"))
    end = datetime.combine(date.today(), datetime.max.time()).timestamp()
    with SCHED.lock:
        today = [i for i in SCHED.items if i["kind"] == "reminder" and i["due"] <= end]
    if today:
        parts.append("Reminders today: " + "; ".join(
            f"{i['text']} at {datetime.fromtimestamp(i['due']):%H:%M}" for i in today) + ".")
    return " ".join(parts)


def _suffix(n: int) -> str:
    return "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
