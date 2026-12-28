"""Turn spoken times like "Friday", "in 20 minutes" or "tomorrow at 9" into datetimes."""

import re
from datetime import date, datetime, timedelta

import dateparser

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_when(text: str, now: datetime | None = None) -> datetime | None:
    now = now or datetime.now()
    t = text.lower().strip()
    t = re.sub(r"^(on|by|at|due|for|this coming)\s+", "", t)
    t = re.sub(r"^this\s+(?=(" + "|".join(WEEKDAYS) + r"))", "", t)
    t = t.replace("tonight", "today at 8pm")

    # dateparser treats a bare weekday as the most recent one, so handle "friday" / "next friday" ourselves.
    m = re.fullmatch(r"(next\s+)?(" + "|".join(WEEKDAYS) + r")(?:\s+at\s+(.+))?", t)
    if m:
        ahead = (WEEKDAYS.index(m.group(2)) - now.weekday()) % 7 or 7
        if m.group(1):
            ahead += 7
        day = (now + timedelta(days=ahead)).replace(hour=9, minute=0, second=0, microsecond=0)
        if m.group(3):
            tm = dateparser.parse(m.group(3), settings={"RELATIVE_BASE": now})
            if tm:
                day = day.replace(hour=tm.hour, minute=tm.minute)
        return day

    return dateparser.parse(
        t,
        languages=["en"],
        settings={"RELATIVE_BASE": now, "PREFER_DATES_FROM": "future", "PREFER_DAY_OF_MONTH": "first"},
    )


def week_end(today: date) -> date:
    """Sunday of the current week (weeks start on Monday)."""
    return today + timedelta(days=6 - today.weekday())


def spoken_date(d: date, today: date | None = None) -> str:
    today = today or date.today()
    delta = (d - today).days
    if delta == 0:
        return "today"
    if delta == 1:
        return "tomorrow"
    if delta == -1:
        return "yesterday"
    if 1 < delta < 7:
        return d.strftime("%A")
    return d.strftime("%A %d %B").replace(" 0", " ")
