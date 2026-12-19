import io

import pytest

from gateway import users
from gateway.auth import UserStore

PW = "correct horse battery"


def run(tmp_path, monkeypatch, *argv, stdin=PW + "\n"):
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    return users.main(["--db", str(tmp_path / "u.db"), *argv])


def test_add_then_sign_in_works(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, "add", "Clerk1", "--role", "staff", "--password-stdin")
    assert "Created staff account 'clerk1'" in capsys.readouterr().out
    assert UserStore(tmp_path / "u.db").authenticate("clerk1", PW)[1] == "ok"


def test_weak_password_and_duplicates_exit_with_a_message(tmp_path, monkeypatch):
    with pytest.raises(SystemExit) as e:
        run(tmp_path, monkeypatch, "add", "clerk1", "--password-stdin", stdin="short\n")
    assert "at least" in str(e.value)
    run(tmp_path, monkeypatch, "add", "clerk1", "--password-stdin")
    with pytest.raises(SystemExit) as e:
        run(tmp_path, monkeypatch, "add", "clerk1", "--password-stdin")
    assert "already exists" in str(e.value)


def test_list_shows_state_but_never_a_hash(tmp_path, monkeypatch, capsys):
    run(tmp_path, monkeypatch, "add", "clerk1", "--password-stdin")
    run(tmp_path, monkeypatch, "add", "officer1", "--role", "dpo", "--password-stdin")
    run(tmp_path, monkeypatch, "disable", "clerk1")
    capsys.readouterr()
    run(tmp_path, monkeypatch, "list")
    out = capsys.readouterr().out
    assert "clerk1" in out and "disabled" in out and "officer1" in out and "dpo" in out
    assert "scrypt" not in out and PW not in out


def test_unknown_user_is_a_clean_error(tmp_path, monkeypatch):
    with pytest.raises(SystemExit) as e:
        run(tmp_path, monkeypatch, "disable", "ghost")
    assert "No such user" in str(e.value)


def test_passwd_replaces_the_password(tmp_path, monkeypatch):
    run(tmp_path, monkeypatch, "add", "clerk1", "--password-stdin")
    run(tmp_path, monkeypatch, "passwd", "clerk1", "--password-stdin", stdin="a brand new passphrase\n")
    s = UserStore(tmp_path / "u.db")
    assert s.authenticate("clerk1", "a brand new passphrase")[1] == "ok"
    assert s.authenticate("clerk1", PW)[0] is None
