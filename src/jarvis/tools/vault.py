"""Feature 5: the Obsidian vault as memory, notes and tasks.

Jarvis/Memory.md   facts to remember, loaded into every prompt
Daily/YYYY-MM-DD.md  notes and logs for the day
Tasks.md           tasks in Obsidian Tasks format: "- [ ] text 📅 YYYY-MM-DD"
"""

import difflib
import re
from datetime import date, datetime

from .. import config
from ..dates import parse_when, spoken_date, week_end
from . import tool

TASK_RE = re.compile(r"^- \[( |x)\] (.+?)(?: 📅 (\d{4}-\d{2}-\d{2}))?(?: ✅ \d{4}-\d{2}-\d{2})?\s*$")


def vault():
    v = config.VAULT
    (v / "Jarvis").mkdir(parents=True, exist_ok=True)
    (v / "Daily").mkdir(exist_ok=True)
    return v


def _append(path, line: str, header: str = ""):
    new = not path.exists()
    with open(path, "a", encoding="utf-8") as f:
        if new and header:
            f.write(header)
        f.write(line.rstrip() + "\n")


def memory_text() -> str:
    p = vault() / "Jarvis" / "Memory.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def daily_note(line: str):
    today = date.today().isoformat()
    _append(vault() / "Daily" / f"{today}.md", line, header=f"# {today}\n\n")


@tool(direct=True)
def remember(fact: str) -> str:
    """Store a fact about the user or their life to remember permanently, for example "my thesis checkpoint is December 18".

    Args:
        fact: The fact, written as a short sentence.
    """
    _append(vault() / "Jarvis" / "Memory.md", f"- {fact.strip()} (noted {date.today().isoformat()})",
            header="# Things Jarvis remembers\n\n")
    return "Remembered."


@tool(direct=True)
def forget(fact: str) -> str:
    """Remove a remembered fact that is wrong or out of date.

    Args:
        fact: Words from the fact to remove.
    """
    p = vault() / "Jarvis" / "Memory.md"
    lines = memory_text().splitlines()
    facts = [l for l in lines if l.startswith("- ")]
    match = difflib.get_close_matches(f"- {fact}", facts, n=1, cutoff=0.3)
    if not match:
        return "I don't have anything like that remembered."
    lines.remove(match[0])
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"Forgot: {match[0][2:]}"


@tool(direct=True)
def add_note(text: str) -> str:
    """Write a quick note or idea into today's daily note.

    Args:
        text: The note's content.
    """
    daily_note(f"- {datetime.now():%H:%M} {text.strip()}")
    return "Noted."


def read_tasks() -> list[dict]:
    p = vault() / "Tasks.md"
    if not p.exists():
        return []
    tasks = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines()):
        m = TASK_RE.match(line)
        if m:
            due = date.fromisoformat(m.group(3)) if m.group(3) else None
            tasks.append({"line": i, "done": m.group(1) == "x", "text": m.group(2).strip(), "due": due})
    return tasks


@tool(direct=True)
def add_task(task: str, due: str = "") -> str:
    """Add a task to the task list, optionally with a due date.

    Args:
        task: What needs doing, without the date, for example "submit VR report".
        due: When it is due as the user said it, for example "Friday", "tomorrow", "January 15". Empty if no date.
    """
    line = f"- [ ] {task.strip()}"
    when = ""
    if due.strip():
        d = parse_when(due)
        if d is None:
            return f"I couldn't understand the date {due}."
        line += f" 📅 {d.date().isoformat()}"
        when = f", due {spoken_date(d.date())}"
    _append(vault() / "Tasks.md", line, header="# Tasks\n\n")
    return f"Added {task.strip()}{when}."


@tool()
def list_tasks(period: str = "week") -> str:
    """List open tasks.

    Args:
        period: "today" (due today or overdue), "week" (due by Sunday or overdue), or "all".
    """
    today = date.today()
    limit = {"today": today, "week": week_end(today)}.get(period)
    open_ = [t for t in read_tasks() if not t["done"]]
    if limit:
        open_ = [t for t in open_ if t["due"] and t["due"] <= limit]
    if not open_:
        return "No open tasks" + (" due " + ("today" if period == "today" else "this week") if limit else "") + "."
    open_.sort(key=lambda t: t["due"] or date.max)

    def say(t):
        if not t["due"]:
            return t["text"]
        if t["due"] < today:
            return f"{t['text']}, overdue since {spoken_date(t['due'])}"
        return f"{t['text']}, due {spoken_date(t['due'])}"

    return f"{len(open_)} open: " + "; ".join(say(t) for t in open_) + "."


@tool(direct=True)
def complete_task(task: str) -> str:
    """Mark a task as done.

    Args:
        task: Words from the task's text.
    """
    tasks = [t for t in read_tasks() if not t["done"]]
    names = [t["text"].lower() for t in tasks]
    match = difflib.get_close_matches(task.lower(), names, n=1, cutoff=0.3)
    if not match:
        sub = [n for n in names if task.lower() in n]
        match = sub[:1]
    if not match:
        return f"No open task like {task}."
    t = tasks[names.index(match[0])]
    p = vault() / "Tasks.md"
    lines = p.read_text(encoding="utf-8").splitlines()
    lines[t["line"]] = lines[t["line"]].replace("- [ ]", "- [x]", 1) + f" ✅ {date.today().isoformat()}"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"Marked {t['text']} as done."


@tool()
def read_daily_note(day: str = "today") -> str:
    """Read what's in the daily note for a day: notes, logs, searches.

    Args:
        day: "today", "yesterday", or a date as the user said it.
    """
    d = date.today() if day.lower().strip() == "today" else (parse_when(day) or datetime.now()).date()
    if day.lower().strip() == "yesterday":
        d = date.fromordinal(date.today().toordinal() - 1)
    p = vault() / "Daily" / f"{d.isoformat()}.md"
    if not p.exists():
        return f"There's no daily note for {spoken_date(d)}."
    body = "\n".join(l for l in p.read_text(encoding="utf-8").splitlines() if not l.startswith("# "))
    return f"Daily note for {spoken_date(d)} (summarize it briefly):\n{body[:2000]}"


@tool()
def search_notes(query: str) -> str:
    """Search every note in the Obsidian vault for words.

    Args:
        query: The words to look for.
    """
    want = [w for w in query.lower().split() if len(w) > 2]
    if not want:
        return "What should I look for?"
    hits = []
    for p in sorted(vault().rglob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True):
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if all(w in line.lower() for w in want):
                hits.append(f"{p.stem}: {line.strip('- ').strip()[:160]}")
    if not hits:
        return f"Nothing in your notes mentions {query}."
    return f"{len(hits)} matching line{'s' * (len(hits) != 1)}:\n" + "\n".join(hits[:8])
