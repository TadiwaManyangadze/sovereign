import sqlite3

import pytest

from gateway.auth import (LOCK_SECONDS, MAX_FAILURES, SESSION_ABSOLUTE, SESSION_IDLE, UserStore,
                          hash_password, validate_password, verify_password)

PW = "correct horse battery"


@pytest.fixture
def store(tmp_path):
    s = UserStore(tmp_path / "users.db")
    s.create("clerk", PW, "staff")
    return s


# ---- passwords
def test_hash_verifies_and_rejects_wrong_password():
    h = hash_password(PW)
    assert verify_password(PW, h)
    assert not verify_password(PW + "x", h)
    assert not verify_password("", h)


def test_every_hash_uses_a_fresh_salt():
    assert hash_password(PW) != hash_password(PW)


def test_damaged_or_foreign_hashes_fail_closed():
    for bad in ["", "plaintext", "md5$aa$bb", "scrypt$x$y$z$a$b", "scrypt$16384$8$1$!!$!!"]:
        assert verify_password(PW, bad) is False


@pytest.mark.parametrize("pw", ["short", "a" * 9, "clerk", "password123", "aaaaaaaaaaaa", "x" * 300])
def test_weak_passwords_are_refused(pw):
    with pytest.raises(ValueError):
        validate_password(pw, "clerk")


# ---- accounts
def test_passwords_are_never_stored_in_the_clear(store):
    assert PW.encode() not in store.path.read_bytes()


def test_duplicate_and_invalid_accounts_are_refused(store):
    with pytest.raises(ValueError):
        store.create("CLERK", PW, "staff")                # usernames are case-insensitive
    with pytest.raises(ValueError):
        store.create("a", PW, "staff")                    # too short
    with pytest.raises(ValueError):
        store.create("bad name!", PW, "staff")
    with pytest.raises(ValueError):
        store.create("boss", PW, "admin")                 # not a role


def test_login_succeeds_with_any_letter_case_in_the_username(store):
    user, reason = store.authenticate("  CLERK ", PW)
    assert reason == "ok" and user.username == "clerk" and user.role == "staff"


# ---- lockout
def test_wrong_passwords_lock_the_account_even_for_the_right_password(store):
    for _ in range(MAX_FAILURES):
        assert store.authenticate("clerk", "wrong-password-1", now=1000)[0] is None
    user, reason = store.authenticate("clerk", PW, now=1001)
    assert user is None and reason == "locked"


def test_the_lock_expires(store):
    for _ in range(MAX_FAILURES):
        store.authenticate("clerk", "wrong-password-1", now=1000)
    assert store.authenticate("clerk", PW, now=1000 + LOCK_SECONDS - 1)[1] == "locked"
    assert store.authenticate("clerk", PW, now=1000 + LOCK_SECONDS + 1)[1] == "ok"


def test_a_success_resets_the_failure_count(store):
    for _ in range(MAX_FAILURES - 1):
        store.authenticate("clerk", "wrong-password-1", now=1000)
    assert store.authenticate("clerk", PW, now=1001)[1] == "ok"
    for _ in range(MAX_FAILURES - 1):
        store.authenticate("clerk", "wrong-password-1", now=1002)
    assert store.authenticate("clerk", PW, now=1003)[1] == "ok"      # still not locked


def test_unknown_users_and_oversized_passwords_fail_without_errors(store):
    assert store.authenticate("nobody", PW) == (None, "bad_credentials")
    assert store.authenticate("clerk", "x" * 5000) == (None, "bad_credentials")
    assert store.authenticate("", "") == (None, "bad_credentials")
    assert store.authenticate("clerk'; DROP TABLE users;--", PW) == (None, "bad_credentials")
    assert store.authenticate("clerk", PW)[1] == "ok"                # the table is intact


def test_disabled_accounts_cannot_sign_in_and_lose_their_sessions(store):
    token = store.create_session("clerk")
    assert store.get_session(token) is not None
    store.set_disabled("clerk", True)
    assert store.get_session(token) is None
    assert store.authenticate("clerk", PW) == (None, "disabled")
    store.set_disabled("clerk", False)
    assert store.authenticate("clerk", PW)[1] == "ok"


def test_changing_a_password_ends_existing_sessions_and_unlocks(store):
    token = store.create_session("clerk")
    for _ in range(MAX_FAILURES):
        store.authenticate("clerk", "wrong-password-1", now=1000)
    store.set_password("clerk", "another long passphrase")
    assert store.get_session(token) is None
    assert store.authenticate("clerk", "another long passphrase", now=1001)[1] == "ok"
    assert store.authenticate("clerk", PW, now=1001)[1] == "bad_credentials"


# ---- sessions
def test_session_tokens_are_random_and_only_their_hash_is_stored(store):
    a, b = store.create_session("clerk"), store.create_session("clerk")
    assert a != b and len(a) >= 40
    with sqlite3.connect(store.path) as c:
        stored = [r[0] for r in c.execute("SELECT token_hash FROM sessions")]
    assert a not in stored and b not in stored and len(stored) == 2


def test_idle_sessions_expire_and_activity_keeps_them_alive(store):
    token = store.create_session("clerk", now=0)
    assert store.get_session(token, now=SESSION_IDLE - 10) is not None
    assert store.get_session(token, now=SESSION_IDLE - 10 + SESSION_IDLE - 10) is not None  # slid forward
    assert store.get_session(token, now=10 * SESSION_ABSOLUTE) is None


def test_sessions_have_an_absolute_limit(store):
    token = store.create_session("clerk", now=0)
    now = 0
    while now < SESSION_ABSOLUTE - 600:
        now += 600
        assert store.get_session(token, now=now) is not None           # kept alive by activity
    assert store.get_session(token, now=SESSION_ABSOLUTE + 1) is None  # but not forever


def test_logout_deletes_the_session_and_junk_tokens_are_harmless(store):
    token = store.create_session("clerk")
    store.delete_session(token)
    assert store.get_session(token) is None
    for junk in [None, "", "nope", "x" * 500, "' OR 1=1 --"]:
        assert store.get_session(junk) is None
        store.delete_session(junk)


def test_production_hashing_cost_is_not_weakened():
    from gateway.auth import _SCRYPT_DEFAULT
    assert _SCRYPT_DEFAULT["n"] >= 2 ** 15 and _SCRYPT_DEFAULT["r"] >= 8 and _SCRYPT_DEFAULT["p"] >= 3


def test_old_hashes_keep_working_after_the_cost_is_raised():
    import hashlib, base64, os
    salt = os.urandom(16)
    dk = hashlib.scrypt(PW.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    old = "scrypt$16384$8$1$%s$%s" % (base64.b64encode(salt).decode(), base64.b64encode(dk).decode())
    assert verify_password(PW, old)
