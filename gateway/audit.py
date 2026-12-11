"""Tamper-evident audit log: append-only JSON Lines, hash-chained.

Each entry stores the hash of the previous entry, so editing, deleting or
reordering any line breaks every hash after it. If AUDIT_KEY is set, hashes are
HMAC-SHA256 keyed: someone with write access to the file but not the key cannot
recompute a valid chain.

What it does NOT protect against (see docs/audit.md):
  * Tail truncation: removing the newest entries leaves a valid chain. Record the
    head hash somewhere else (or use --expect-head / --expect-count) to detect it.
  * An attacker who has the key, or who replaces the whole file when unkeyed.
  * Multiple server processes writing one file: run a single worker.

The log never contains prompt text or personal data: only counts, sizes, status.
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _digest(body: dict, key: bytes | None) -> str:
    data = _canon(body).encode()
    if key:
        return hmac.new(key, data, hashlib.sha256).hexdigest()
    return hashlib.sha256(data).hexdigest()


class AuditLog:
    def __init__(self, path, key: bytes | None = None):
        self.path = Path(path)
        self.key = key
        self._lock = threading.Lock()
        self._seq, self._head = self._load_head()

    def _load_head(self):
        if not self.path.exists():
            return 0, GENESIS
        last = None
        with open(self.path, "rb") as f:
            for line in f:
                if line.strip():
                    last = line
        if last is None:
            return 0, GENESIS
        entry = json.loads(last)  # a corrupt last line must stop the server, not be skipped
        return entry["seq"] + 1, entry["hash"]

    @property
    def head(self) -> str:
        return self._head

    def append(self, event: str, **details) -> dict:
        with self._lock:
            body = {"seq": self._seq,
                    "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "event": event, "keyed": bool(self.key), "prev": self._head, **details}
            entry = {**body, "hash": _digest(body, self.key)}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(_canon(entry) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self._seq += 1
            self._head = entry["hash"]
            return entry


def verify(path, key: bytes | None = None, expect_head: str | None = None,
           expect_count: int | None = None) -> dict:
    """Recompute the whole chain. Returns {ok, entries, head, problem, line}."""
    res = {"ok": False, "entries": 0, "head": GENESIS, "problem": None, "line": None}

    def fail(msg, line=None):
        res.update(ok=False, problem=msg, line=line)
        return res

    head, n = GENESIS, 0
    p = Path(path)
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for lineno, raw in enumerate(f, 1):
                if not raw.strip():
                    continue
                try:
                    e = json.loads(raw)
                    body = {k: v for k, v in e.items() if k != "hash"}
                    stored = e["hash"]
                    seq, prev = e["seq"], e["prev"]
                except (ValueError, KeyError, AttributeError):
                    return fail(f"line {lineno} is not a valid audit entry", lineno)
                if seq != n:
                    return fail(f"sequence break at line {lineno}: expected {n}, found {seq}", lineno)
                if prev != head:
                    return fail(f"chain broken at line {lineno}: previous-hash mismatch", lineno)
                keyed = bool(e.get("keyed"))
                if keyed and not key:
                    return fail("log is keyed but no AUDIT_KEY was supplied", lineno)
                if key and not keyed:
                    return fail(f"line {lineno} is unkeyed but a key was supplied (downgrade?)", lineno)
                if not hmac.compare_digest(_digest(body, key if keyed else None), str(stored)):
                    return fail(f"entry {seq} (line {lineno}) was modified: hash mismatch", lineno)
                head, n = stored, n + 1
    res.update(entries=n, head=head)
    if expect_count is not None and n != expect_count:
        return fail(f"expected {expect_count} entries but found {n} (truncation?)")
    if expect_head is not None and head != expect_head:
        return fail("head hash differs from the recorded value (truncation or rewrite?)")
    res["ok"] = True
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verify the Sovereign audit log.")
    ap.add_argument("path", nargs="?", default=os.getenv("AUDIT_LOG", "audit/audit.jsonl"))
    ap.add_argument("--expect-head")
    ap.add_argument("--expect-count", type=int)
    a = ap.parse_args(argv)
    k = os.getenv("AUDIT_KEY")
    r = verify(a.path, k.encode() if k else None, a.expect_head, a.expect_count)
    if r["ok"]:
        print(f"VERIFIED  {r['entries']} entries  head={r['head']}")
        return 0
    print(f"FAILED    {r['problem']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())