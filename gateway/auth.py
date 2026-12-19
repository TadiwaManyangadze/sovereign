"""Accounts and sessions for Sovereign. Standard library only.

Design (see docs/auth.md for the threat model):
  * passwords hashed with scrypt (random salt per password), compared in constant time
  * sessions are random tokens kept server-side; only a SHA-256 of the token is stored,
    so a leaked database cannot be replayed, and logout really ends a session
  * accounts lock for 15 minutes after 5 wrong passwords
  * unknown usernames cost the same time as wrong passwords (no account probing by timing)
  * the web API never creates accounts: an administrator uses `python -m gateway.users`

Nothing here touches the disk until the first request, so importing it has no side effects.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

ROLES = ("staff", "dpo")
MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60
SESSION_IDLE = 30 * 60
SESSION_ABSOLUTE = 8 * 60 * 60
MIN_PASSWORD = 10
MAX_PASSWORD = 256
_TOUCH_EVERY = 60
# Cost settings. N=2^15, r=8, p=3 is one of OWASP's published equal-strength scrypt options
# (check current guidance before relying on this). It needs ~32 MB of RAM per sign-in attempt.
_SCRYPT_DEFAULT = dict(n=2 ** 15, r=8, p=3)
_SCRYPT = dict(_SCRYPT_DEFAULT)        # tests lower this so the suite stays fast
_MAXMEM = 64 * 1024 * 1024
_USERNAME = re.compile(r"^[a-z0-9._-]{3,32}$")
_COMMON = {"password", "passw0rd", "1234567890", "qwertyuiop", "iloveyou12", "administrator",
           "welcome123", "zimbabwe123", "letmein123", "password123"}


@dataclass(frozen=True)
class User:
    username: str
    role: str


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=_MAXMEM, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, dk = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(dk)
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt),
                             n=int(n), r=int(r), p=int(p), dklen=len(expected), maxmem=_MAXMEM)
        return hmac.compare_digest(got, expected)
    except (ValueError, TypeError):
        return False


_dummy_hash = None


def _burn_time(password: str) -> None:
    """Spend the same time a real check would, so unknown users cannot be told apart."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password("timing-equaliser-not-a-real-password")
    verify_password(password[:MAX_PASSWORD], _dummy_hash)


def validate_password(password: str, username: str = "") -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password must be at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_PASSWORD:
        raise ValueError(f"Password must be at most {MAX_PASSWORD} characters.")
    if password.lower() == username.lower() or password.lower() in _COMMON:
        raise ValueError("That password is too easy to guess.")
    if len(set(password)) < 4:
        raise ValueError("That password is too repetitive.")


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class UserStore:
    def __init__(self, path):
        self.path = Path(path)
        self._ready = False

    def _conn(self):
        if not self._ready:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            first = not self.path.exists()
            with closing(sqlite3.connect(self.path, timeout=10)) as c:
                c.executescript("""
                    CREATE TABLE IF NOT EXISTS users(
                        username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('staff','dpo')),
                        disabled INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0,
                        locked_until REAL NOT NULL DEFAULT 0, created REAL NOT NULL);
                    CREATE TABLE IF NOT EXISTS sessions(
                        token_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
                        created REAL NOT NULL, last_seen REAL NOT NULL, expires REAL NOT NULL);
                """)
            if first:
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
            self._ready = True
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def _run(self, sql, params=(), fetch=None):
        with closing(self._conn()) as c:
            cur = c.execute(sql, params)
            out = cur.fetchone() if fetch == "one" else cur.fetchall() if fetch == "all" else None
            c.commit()
            return out

    # ---- accounts (used by the command-line tool) ----
    def create(self, username: str, password: str, role: str = "staff") -> None:
        username = username.strip().lower()
        if not _USERNAME.match(username):
            raise ValueError("Username must be 3-32 characters: letters, digits, dot, dash, underscore.")
        if role not in ROLES:
            raise ValueError(f"Role must be one of: {', '.join(ROLES)}.")
        validate_password(password, username)
        try:
            self._run("INSERT INTO users(username, pw_hash, role, created) VALUES(?,?,?,?)",
                      (username, hash_password(password), role, time.time()))
        except sqlite3.IntegrityError:
            raise ValueError("That username already exists.")

    def _require(self, username):
        username = username.strip().lower()
        if not self._run("SELECT 1 FROM users WHERE username=?", (username,), "one"):
            raise ValueError("No such user.")
        return username

    def set_password(self, username: str, password: str) -> None:
        username = self._require(username)
        validate_password(password, username)
        self._run("UPDATE users SET pw_hash=?, failed=0, locked_until=0 WHERE username=?",
                  (hash_password(password), username))
        self._run("DELETE FROM sessions WHERE username=?", (username,))   # old sessions end

    def set_disabled(self, username: str, disabled: bool) -> None:
        username = self._require(username)
        self._run("UPDATE users SET disabled=? WHERE username=?", (int(disabled), username))
        if disabled:
            self._run("DELETE FROM sessions WHERE username=?", (username,))

    def unlock(self, username: str) -> None:
        username = self._require(username)
        self._run("UPDATE users SET failed=0, locked_until=0 WHERE username=?", (username,))

    def list_users(self):
        rows = self._run("SELECT username, role, disabled, locked_until FROM users ORDER BY username",
                         fetch="all")
        return [dict(r) for r in rows]

    def known(self, username: str):
        """The normalised username if the account exists, else None (safe to write to a log)."""
        u = (username or "").strip().lower()
        if not _USERNAME.match(u):
            return None
        return u if self._run("SELECT 1 FROM users WHERE username=?", (u,), "one") else None

    # ---- logging in ----
    def authenticate(self, username: str, password: str, now=None):
        """Return (User, "ok") or (None, reason). Reasons are for the audit log only."""
        now = time.time() if now is None else now
        password = password or ""
        uname = (username or "").strip().lower()
        row = None
        if _USERNAME.match(uname) and len(password) <= MAX_PASSWORD:
            row = self._run("SELECT * FROM users WHERE username=?", (uname,), "one")
        if row is None:
            _burn_time(password)
            return None, "bad_credentials"
        ok = verify_password(password, row["pw_hash"])      # always check: constant work
        if row["locked_until"] > now:
            return None, "locked"
        if row["disabled"]:
            return None, "disabled"
        if not ok:
            failed = row["failed"] + 1
            if failed >= MAX_FAILURES:
                self._run("UPDATE users SET failed=0, locked_until=? WHERE username=?",
                          (now + LOCK_SECONDS, uname))
            else:
                self._run("UPDATE users SET failed=? WHERE username=?", (failed, uname))
            return None, "bad_credentials"
        self._run("UPDATE users SET failed=0, locked_until=0 WHERE username=?", (uname,))
        return User(uname, row["role"]), "ok"

    # ---- sessions ----
    def create_session(self, username: str, now=None) -> str:
        now = time.time() if now is None else now
        token = secrets.token_urlsafe(32)
        self._run("DELETE FROM sessions WHERE expires < ?", (now,))
        self._run("INSERT INTO sessions(token_hash, username, created, last_seen, expires) VALUES(?,?,?,?,?)",
                  (_sha(token), username, now, now, now + SESSION_ABSOLUTE))
        return token

    def get_session(self, token, now=None):
        if not token or len(token) > 200:
            return None
        now = time.time() if now is None else now
        th = _sha(token)
        row = self._run("""SELECT s.last_seen, s.expires, u.username, u.role, u.disabled
                           FROM sessions s JOIN users u ON u.username = s.username
                           WHERE s.token_hash=?""", (th,), "one")
        if row is None:
            return None
        if now >= row["expires"] or now - row["last_seen"] > SESSION_IDLE or row["disabled"]:
            self._run("DELETE FROM sessions WHERE token_hash=?", (th,))
            return None
        if now - row["last_seen"] > _TOUCH_EVERY:
            self._run("UPDATE sessions SET last_seen=? WHERE token_hash=?", (now, th))
        return User(row["username"], row["role"])

    def delete_session(self, token) -> None:
        if token and len(token) <= 200:
            self._run("DELETE FROM sessions WHERE token_hash=?", (_sha(token),))
