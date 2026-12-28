"""Settings loaded from config.toml at the project root."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "models"
DATA = ROOT / "data"
LOGS = ROOT / "logs"


def _load() -> dict:
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


CFG = _load()


def path(value: str) -> Path:
    return Path(value).expanduser()


VAULT = path(CFG["vault"]["path"])
PROJECTS = path(CFG["paths"]["projects"])
PERSONA = (ROOT / "persona.txt").read_text(encoding="utf-8")

for d in (DATA, LOGS):
    d.mkdir(exist_ok=True)
