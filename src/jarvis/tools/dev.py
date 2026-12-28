"""Read-only git overview of the projects folder."""

import subprocess

from ..config import PROJECTS
from . import tool
from .pc import CREATE_NO_WINDOW


def _git(repo, *args) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, encoding="utf-8",
                          errors="replace", creationflags=CREATE_NO_WINDOW, timeout=10).stdout.strip()


@tool()
def git_status(project: str = "") -> str:
    """Which projects have uncommitted changes or unpushed commits (read-only), or the status of one project.

    Args:
        project: A project folder name, or empty for all projects.
    """
    repos = sorted(p for p in PROJECTS.iterdir() if (p / ".git").exists()) if PROJECTS.exists() else []
    if project.strip():
        key = project.lower().replace(" ", "-")
        repos = [r for r in repos if key in r.name.lower()]
        if not repos:
            return f"No project called {project}."
    report = []
    for r in repos:
        changed = len([l for l in _git(r, "status", "--porcelain").splitlines() if l])
        ahead = _git(r, "rev-list", "--count", "@{u}..HEAD") if _git(r, "rev-parse", "--abbrev-ref", "@{u}") else ""
        last = _git(r, "log", "-1", "--format=%cr: %s").rstrip(".")
        if project.strip():
            report.append(f"{r.name}: {changed} changed files, {ahead or 'no'} unpushed commits, last commit {last}.")
        elif changed or (ahead and ahead != "0"):
            bits = [f"{changed} changed files" if changed else "", f"{ahead} unpushed commits" if ahead not in ("", "0") else ""]
            report.append(f"{r.name}: " + ", ".join(b for b in bits if b))
    if not report:
        return f"All {len(repos)} projects are clean and pushed."
    return "; ".join(report) + "."
