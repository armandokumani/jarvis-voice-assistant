import pytest

from jarvis import config


@pytest.fixture(autouse=True)
def tmp_vault(tmp_path, monkeypatch):
    """Every test gets an empty vault, so the real one is never touched."""
    monkeypatch.setattr(config, "VAULT", tmp_path / "vault")
    return tmp_path / "vault"
