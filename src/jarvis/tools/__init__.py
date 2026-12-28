"""Tool registry. Every tool has a safety tier.

safe:    reads, plus small reversible actions (notes, tasks, timers, volume, opening apps). Runs at once.
confirm: actions that interrupt you or close things. Jarvis asks first and waits for "confirm".
blocked: never run in v1 (deleting files and the like). Nothing is registered here yet.
"""

from dataclasses import dataclass
from typing import Callable

SAFE, CONFIRM, BLOCKED = "safe", "confirm", "blocked"


@dataclass
class Tool:
    fn: Callable
    tier: str
    describe: Callable[[dict], str] | None  # spoken description used when asking for confirmation
    direct: bool  # the result is already a sentence Jarvis can say, so no second model call is needed


TOOLS: dict[str, Tool] = {}


def tool(tier: str = SAFE, describe: Callable[[dict], str] | None = None, direct: bool = False):
    """Register a function as a tool. Ollama builds the schema from its signature and Google-style docstring."""

    def wrap(fn):
        TOOLS[fn.__name__] = Tool(fn, tier, describe, direct)
        return fn

    return wrap


def load_all():
    # Importing the modules runs their @tool decorators.
    from . import pc, desktop, vault, daily, web, mail, info, dev  # noqa: F401
    return TOOLS
