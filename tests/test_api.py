import httpx
from fastapi.testclient import TestClient

from gateway import main

client = TestClient(main.app)


def fake_ollama(monkeypatch, reply, seen):
    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json):
            seen["prompt"] = json["prompt"]
            req = httpx.Request("POST", url)
            return httpx.Response(200, json={"response": reply}, request=req)

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_homepage_served():
    r = client.get("/")
    assert r.status_code == 200 and "Sovereign" in r.text


def test_pii_never_reaches_model(monkeypatch):
    seen = {}
    fake_ollama(monkeypatch, "ok", seen)
    r = client.post("/v1/chat", json={"prompt": "Call 0771234567 re ID 63-123456 A 42"})
    assert r.status_code == 200
    assert "0771234567" not in seen["prompt"]
    assert "63-123456" not in seen["prompt"]
    assert r.json()["redactions"] == {"ZW_NATIONAL_ID": 1, "ZW_PHONE": 1}
    assert "0771234567" not in r.json()["sent_to_model"]


def test_rehydration_restores_values(monkeypatch):
    seen = {}
    fake_ollama(monkeypatch, "Dear citizen, we will call [ZW_PHONE_1] soon.", seen)
    r = client.post("/v1/chat", json={"prompt": "Phone is 0771234567"})
    assert r.json()["answer"] == "Dear citizen, we will call 0771234567 soon."