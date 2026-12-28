"""Feature 9: hand a request to Claude Code (`claude -p`) on the existing subscription.

Never the pay-per-use API: if ANTHROPIC_API_KEY is set, Claude Code would bill that key, so we refuse.
v1 runs Claude read-only (it can look at files, git history and the web, but not edit anything).
"""

import os
import shutil
import socket
import subprocess
from datetime import datetime

from .config import CFG, PROJECTS
from .tools import vault

READ_ONLY_TOOLS = "Read,Grep,Glob,WebSearch,WebFetch,Bash(git log:*),Bash(git show:*),Bash(git status:*),Bash(git diff:*)"

INSTRUCTIONS = (
    "You are answering a voice request relayed by Armando's local assistant. The working directory is his "
    "projects folder (one subfolder per project). Answer the request. Then end with a final line that starts "
    "with SPOKEN: followed by at most two short plain sentences summarising the answer for text-to-speech "
    "(no markdown, no URLs, no code).\n\nRequest: "
)


def online(host="api.anthropic.com", port=443, timeout=3) -> bool:
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def ask_claude(request: str) -> str:
    """Run the request through Claude Code and return the spoken summary. The full answer goes to the daily note."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "I won't ask Claude while an API key is set, sir, as that would bill per use."
    exe = shutil.which("claude")
    if not exe:
        return "Claude Code isn't installed on this machine, sir."
    if not online():
        return "Claude is unreachable, sir. There seems to be no internet connection."
    try:
        out = subprocess.run(
            # The prompt goes through stdin: on Windows `claude` is a .cmd shim, and cmd.exe cuts arguments at newlines.
            [exe, "-p", "--output-format", "text", "--allowedTools", READ_ONLY_TOOLS], input=INSTRUCTIONS + request,
            cwd=PROJECTS, capture_output=True, text=True, encoding="utf-8",
            timeout=CFG["claude"]["timeout_seconds"], creationflags=0x08000000,
        )
    except subprocess.TimeoutExpired:
        return "Claude took too long to answer, sir."
    text = out.stdout.strip()
    if out.returncode != 0 or not text:
        return "Claude couldn't answer that, sir. " + (out.stderr.strip().splitlines() or [""])[-1][:120]
    body, _, spoken = text.rpartition("SPOKEN:")
    spoken = spoken.strip() or text.splitlines()[-1]
    full = (body or text).strip()
    vault.daily_note(f"- {datetime.now():%H:%M} Asked Claude: {request}\n\n" + _quote(full) + "\n")
    return spoken


def _quote(text: str) -> str:
    return "\n".join("> " + line for line in text.splitlines())
