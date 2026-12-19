import pytest

from gateway import auth, main
from gateway.audit import AuditLog
from gateway.auth import User


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """Tests must not depend on the shell's BACKEND, write to the real audit log, or need a login.

    Access control is bypassed with FastAPI's dependency overrides (test-only; there is no
    production switch). tests/test_login_api.py removes the overrides to test the real thing.
    """
    monkeypatch.setitem(auth._SCRYPT, "n", 2 ** 4)      # cheap password hashing for tests only
    monkeypatch.setitem(auth._SCRYPT, "p", 1)
    monkeypatch.setattr(main, "BACKEND", "ollama")
    monkeypatch.setattr(main, "audit", AuditLog(tmp_path / "audit.jsonl"))
    main.app.dependency_overrides[main.current_user] = lambda: User("tester", "dpo")
    main.app.dependency_overrides[main.require_csrf] = lambda: None
    yield
    main.app.dependency_overrides.clear()
