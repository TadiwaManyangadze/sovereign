import pytest

from gateway import main
from gateway.audit import AuditLog


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """Tests must not depend on the shell's BACKEND or write to the real audit log."""
    monkeypatch.setattr(main, "BACKEND", "ollama")
    monkeypatch.setattr(main, "audit", AuditLog(tmp_path / "audit.jsonl"))