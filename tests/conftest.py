import pytest

from jarvis import config


@pytest.fixture(autouse=True)
def tmp_vault(tmp_path, monkeypatch):
    """Every test gets an empty vault and tool log, so the real ones are never touched."""
    from jarvis import brain
    monkeypatch.setattr(config, "VAULT", tmp_path / "vault")
    monkeypatch.setattr(brain, "LOGS", tmp_path)
    return tmp_path / "vault"
