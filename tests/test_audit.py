import json

from fastapi.testclient import TestClient

from gateway import main
from gateway.audit import AuditLog, verify

KEY = b"test-secret"


def make_log(tmp_path, n=5, key=None):
    log = AuditLog(tmp_path / "a.jsonl", key)
    for i in range(n):
        log.append("chat", status="ok", redactions={"ZW_PHONE": i})
    return log


def rewrite(path, fn):
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    lines = fn(lines)
    path.write_text("".join(json.dumps(x, sort_keys=True, separators=(",", ":")) + "\n" for x in lines))


def test_intact_chain_verifies(tmp_path):
    log = make_log(tmp_path)
    r = verify(log.path)
    assert r["ok"] and r["entries"] == 5 and r["head"] == log.head


def test_empty_or_missing_log_is_ok(tmp_path):
    assert verify(tmp_path / "nope.jsonl")["ok"]


def test_editing_an_entry_is_detected(tmp_path):
    log = make_log(tmp_path)
    rewrite(log.path, lambda L: (L[2].update(redactions={"ZW_PHONE": 0}), L)[1])
    r = verify(log.path)
    assert not r["ok"] and r["line"] == 3


def test_deleting_an_entry_is_detected(tmp_path):
    log = make_log(tmp_path)
    rewrite(log.path, lambda L: L[:2] + L[3:])
    assert not verify(log.path)["ok"]


def test_reordering_is_detected(tmp_path):
    log = make_log(tmp_path)
    rewrite(log.path, lambda L: [L[0], L[2], L[1]] + L[3:])
    assert not verify(log.path)["ok"]


def test_tail_truncation_needs_an_external_anchor(tmp_path):
    log = make_log(tmp_path)
    head, count = log.head, 5
    rewrite(log.path, lambda L: L[:3])
    assert verify(log.path)["ok"]                          # chain alone cannot see this
    assert not verify(log.path, expect_count=count)["ok"]  # an anchor can
    assert not verify(log.path, expect_head=head)["ok"]


def test_keyed_chain_verifies_only_with_the_right_key(tmp_path):
    log = make_log(tmp_path, key=KEY)
    assert verify(log.path, KEY)["ok"]
    assert not verify(log.path, b"wrong")["ok"]
    assert not verify(log.path)["ok"]                      # keyed log, no key supplied


def test_attacker_cannot_recompute_a_keyed_chain(tmp_path):
    keyed = make_log(tmp_path, key=KEY)
    forged = AuditLog(tmp_path / "forged.jsonl")           # attacker rebuilds it unkeyed
    for i in range(5):
        forged.append("chat", status="ok", redactions={"ZW_PHONE": 0})
    keyed.path.write_text(forged.path.read_text())
    assert not verify(keyed.path, KEY)["ok"]               # downgrade rejected


def test_garbage_line_is_reported(tmp_path):
    log = make_log(tmp_path, n=2)
    with open(log.path, "a") as f:
        f.write("not json\n")
    assert not verify(log.path)["ok"]


def test_restart_continues_the_chain(tmp_path):
    log = make_log(tmp_path, n=3)
    again = AuditLog(log.path)
    again.append("chat", status="ok")
    assert verify(log.path)["ok"] and verify(log.path)["entries"] == 4


def test_log_never_contains_personal_data(monkeypatch):
    client = TestClient(main.app)
    monkeypatch.setattr(main, "BACKEND", "echo")
    client.post("/v1/chat", json={"prompt": "Tendai Moyo, ID 63-123456 A 42, phone 0771234567"})
    text = main.audit.path.read_text()
    for secret in ["Tendai", "Moyo", "0771234567", "63-123456"]:
        assert secret not in text
    assert json.loads(text.splitlines()[0])["redactions"]["ZW_PHONE"] == 1


def test_failed_model_call_is_still_logged(monkeypatch):
    client = TestClient(main.app)           # BACKEND=ollama with nothing listening
    monkeypatch.setattr(main, "OLLAMA_URL", "http://127.0.0.1:1")
    assert client.post("/v1/chat", json={"prompt": "hi"}).status_code == 503
    assert json.loads(main.audit.path.read_text().splitlines()[0])["status"] == "error_503"


def test_verify_endpoint(monkeypatch):
    client = TestClient(main.app)
    monkeypatch.setattr(main, "BACKEND", "echo")
    client.post("/v1/chat", json={"prompt": "hello"})
    body = client.get("/audit/verify").json()
    assert body["ok"] and body["entries"] == 1