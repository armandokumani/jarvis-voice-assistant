"""Exact answers the model shouldn't guess: arithmetic, currency, dates, news headlines."""

import ast
import math
import operator
import re
import xml.etree.ElementTree as ET
from datetime import date

import httpx

from ..dates import parse_when, spoken_date
from . import tool

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
       ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS = {"sqrt": math.sqrt, "sin": lambda x: math.sin(math.radians(x)), "cos": lambda x: math.cos(math.radians(x)),
         "tan": lambda x: math.tan(math.radians(x)), "log": math.log10, "ln": math.log, "abs": abs, "round": round,
         "pi": math.pi, "e": math.e}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent too large")
        return OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        return OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS:
        return FUNCS[node.func.id](*[_eval(a) for a in node.args])
    if isinstance(node, ast.Name) and node.id in ("pi", "e"):
        return FUNCS[node.id]
    raise ValueError("unsupported expression")


def spoken_number(x: float) -> str:
    if isinstance(x, float) and x.is_integer() and abs(x) < 1e15:
        x = int(x)
    if isinstance(x, int):
        return f"{x:,}"
    return f"{x:,.4f}".rstrip("0").rstrip(".")


@tool(direct=True)
def calculate(expression: str) -> str:
    """Work out arithmetic exactly. Always use this for maths instead of calculating yourself.

    Args:
        expression: A Python-style expression, for example "0.15 * 240", "(12 + 7) / 3", "sqrt(2)", "2 ** 10".
    """
    expr = expression.replace("^", "**").replace("×", "*").replace("÷", "/").replace(",", "")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"\1/100*", expr)  # "15% of 240"
    try:
        value = _eval(ast.parse(expr, mode="eval").body)
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError) as e:
        return f"I couldn't work out {expression}: {e}."
    return f"That's {spoken_number(value)}."


CURRENCIES = {"euro": "EUR", "euros": "EUR", "dollar": "USD", "dollars": "USD", "pound": "GBP", "pounds": "GBP",
              "yen": "JPY", "franc": "CHF", "francs": "CHF", "lek": "ALL", "leke": "ALL"}


@tool(direct=True)
def convert_currency(amount: float, from_currency: str, to_currency: str) -> str:
    """Convert money between currencies at today's exchange rate.

    Args:
        amount: How much money.
        from_currency: Currency code or name, for example "EUR", "dollars".
        to_currency: Currency code or name, for example "USD", "pounds".
    """
    def code(c):
        return CURRENCIES.get(c.lower().strip(), c.upper().strip())

    src, dst = code(from_currency), code(to_currency)
    try:
        r = httpx.get(f"https://open.er-api.com/v6/latest/{src}", timeout=10)  # free, no key, daily rates
        r.raise_for_status()
        value = float(amount) * r.json()["rates"][dst]
    except (httpx.HTTPError, KeyError, ValueError):
        return f"I couldn't get the rate from {src} to {dst}."
    return f"{spoken_number(float(amount))} {src} is {spoken_number(round(value, 2))} {dst}."


@tool(direct=True)
def days_until(when: str) -> str:
    """How many days until a date, and which weekday it falls on.

    Args:
        when: The date as the user said it, for example "January 15", "Christmas", "next Friday".
    """
    w = {"christmas": "December 25", "new year": "January 1", "new year's": "January 1"}.get(when.lower().strip(), when)
    d = parse_when(w)
    if d is None:
        return f"I couldn't understand the date {when}."
    n = (d.date() - date.today()).days
    on = d.strftime("%A %d %B %Y").replace(" 0", " ")
    if n == 0:
        return f"That's today, {on}."
    if n < 0:
        return f"That was {-n} days ago, on {on}."
    return f"{n} day{'s' * (n != 1)}, on {on}." if n > 1 else f"Tomorrow, {on}."


FEEDS = {"world": "https://feeds.bbci.co.uk/news/world/rss.xml",
         "technology": "https://feeds.bbci.co.uk/news/technology/rss.xml",
         "business": "https://feeds.bbci.co.uk/news/business/rss.xml",
         "science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
         "sport": "https://feeds.bbci.co.uk/sport/rss.xml",
         "uk": "https://feeds.bbci.co.uk/news/uk/rss.xml"}


@tool()
def news_headlines(topic: str = "world") -> str:
    """Today's top news headlines from the BBC.

    Args:
        topic: One of world, technology, business, science, sport, uk.
    """
    url = FEEDS.get(topic.lower().strip(), FEEDS["world"])
    try:
        r = httpx.get(url, timeout=10)
        r.raise_for_status()
        items = ET.fromstring(r.content).findall("./channel/item")[:5]
    except (httpx.HTTPError, ET.ParseError):
        return "The news feed is unreachable."
    titles = [i.findtext("title", "").strip() for i in items]
    return ("Top headlines (read the first three aloud, briefly): " + "; ".join(t for t in titles if t) + ".")


@tool(direct=True)
def date_info(when: str = "today") -> str:
    """The date and weekday of a day, for example "what's the date", "what day is the 15th".

    Args:
        when: "today", "tomorrow", or a date as the user said it.
    """
    d = parse_when(when) if when.lower().strip() != "today" else None
    day = d.date() if d else date.today()
    label = spoken_date(day)
    subject = label.capitalize() if label in ("today", "tomorrow", "yesterday") else "That"
    return f"{subject} is {day.strftime('%A %d %B %Y').replace(' 0', ' ')}."
