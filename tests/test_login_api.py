import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from gateway import main
from gateway.auth import MAX_FAILURES, UserStore

PW = "correct horse battery"
HDR = {"X-Requested-With": "sovereign"}


@pytest.fixture
def web(tmp_path, monkeypatch):
    main.app.dependency_overrides.clear()                 # test the real access control
    store = UserStore(tmp_path / "auth.db")
    store.create("clerk", PW, "staff")
    store.create("officer", PW, "dpo")
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "BACKEND", "echo")
    c = TestClient(main.app)
    c.headers.update(HDR)
    return c


def sign_in(c, user="clerk", pw=PW):
    return c.post("/auth/login", json={"username": user, "password": pw})


def audit_lines():
    return [json.loads(x) for x in main.audit.path.read_text().splitlines()]


def test_everything_private_needs_a_session(web):
    assert web.get("/health").status_code == 401
    assert web.get("/auth/me").status_code == 401
    assert web.get("/audit/verify").status_code == 401
    assert web.post("/v1/chat", json={"prompt": "hi"}).status_code == 401
    assert web.post("/v1/preview", json={"prompt": "hi"}).status_code == 401


def test_the_page_and_the_health_probe_are_public(web):
    assert web.get("/").status_code == 200
    assert web.get("/healthz").json() == {"ok": True}


def test_the_cookie_is_locked_down(web, monkeypatch):
    h = sign_in(web).headers["set-cookie"].lower()
    assert "httponly" in h and "samesite=strict" in h and "path=/" in h and "secure" not in h
    monkeypatch.setattr(main, "COOKIE_SECURE", True)
    assert "secure" in sign_in(web).headers["set-cookie"].lower()


def test_signing_in_unlocks_the_app_and_the_log_names_the_user(web):
    r = sign_in(web)
    assert r.status_code == 200 and r.json() == {"username": "clerk", "role": "staff"}
    assert web.get("/auth/me").json()["username"] == "clerk"
    assert web.post("/v1/chat", json={"prompt": "Phone 0771234567"}).status_code == 200
    events = audit_lines()
    assert [e["event"] for e in events] == ["login", "chat"]
    assert events[0]["user"] == "clerk" and events[1]["user"] == "clerk"


def test_wrong_password_and_unknown_user_are_indistinguishable(web):
    a = sign_in(web, "clerk", "wrong-password-1")
    b = sign_in(web, "nobody", "wrong-password-1")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    assert "set-cookie" not in a.headers and "set-cookie" not in b.headers


def test_repeated_failures_lock_the_account_and_the_log_says_why(web):
    for _ in range(MAX_FAILURES):
        sign_in(web, "clerk", "wrong-password-1")
    r = sign_in(web, "clerk", PW)
    assert r.status_code == 401 and r.json()["detail"] == main.LOGIN_FAILED
    assert audit_lines()[-1] == {**audit_lines()[-1], "event": "login_failed", "reason": "locked", "user": "clerk"}


def test_the_log_never_holds_passwords_or_mistyped_usernames(web):
    sign_in(web, "hunter2-secret-typed-here", "another-secret-password")
    sign_in(web, "clerk", "my-wrong-password-9")
    text = main.audit.path.read_text()
    for secret in ["hunter2", "another-secret", "my-wrong-password", PW]:
        assert secret not in text
    failures = [e for e in audit_lines() if e["event"] == "login_failed"]
    assert failures[0]["user"] is None and failures[1]["user"] == "clerk"


def test_only_the_dpo_can_verify_the_ledger(web):
    sign_in(web, "clerk")
    assert web.get("/audit/verify").status_code == 403
    web.cookies.clear()
    sign_in(web, "officer")
    assert web.get("/audit/verify").status_code == 200


def test_signing_out_really_ends_the_session(web):
    sign_in(web)
    token = web.cookies.get(main.COOKIE_NAME)
    assert web.post("/auth/logout").status_code == 200
    web.cookies.set(main.COOKIE_NAME, token)               # an attacker replays the old cookie
    assert web.post("/v1/chat", json={"prompt": "hi"}).status_code == 401
    assert [e["event"] for e in audit_lines()][-1] == "logout"


def test_posts_without_the_request_header_are_refused(web):
    sign_in(web)
    bare = TestClient(main.app)
    bare.cookies.set(main.COOKIE_NAME, web.cookies.get(main.COOKIE_NAME))
    assert bare.post("/v1/chat", json={"prompt": "hi"}).status_code == 403
    assert bare.post("/auth/login", json={"username": "clerk", "password": PW}).status_code == 403
    assert bare.post("/auth/logout").status_code == 403


def test_a_disabled_account_is_signed_out_immediately(web):
    sign_in(web)
    main.store.set_disabled("clerk", True)
    assert web.get("/auth/me").status_code == 401


def test_stored_passwords_are_not_in_the_database_file(web):
    assert PW.encode() not in main.store.path.read_bytes()
    with sqlite3.connect(main.store.path) as c:
        assert all(h.startswith("scrypt$") for (h,) in c.execute("SELECT pw_hash FROM users"))


def test_a_malformed_login_body_is_a_validation_error_not_a_crash(web):
    assert web.post("/auth/login", json={"username": "clerk"}).status_code == 422
    assert web.post("/auth/login", content="not json", headers={"Content-Type": "application/json"}).status_code == 422
