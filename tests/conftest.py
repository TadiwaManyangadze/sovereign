import pytest

from gateway import main


@pytest.fixture(autouse=True)
def _default_backend(monkeypatch):
    """Tests must not depend on the shell's BACKEND variable."""
    monkeypatch.setattr(main, "BACKEND", "ollama")