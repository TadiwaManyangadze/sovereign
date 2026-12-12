import httpx
from fastapi.testclient import TestClient

from gateway import main

client = TestClient(main.app)


def fake_ollama(monkeypatch, reply, seen, status=200, exc=None):
    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json):
            if exc:
                raise exc
            seen["prompt"] = json["prompt"]
            req = httpx.Request("POST", url)
            return httpx.Response(status, json={"response": reply}, request=req)

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)


def test_homepage_served():
    r = client.get("/")
    assert r.status_code == 200 and "Sovereign" in r.text


def test_health_echo(monkeypatch):
    monkeypatch.setattr(main, "BACKEND", "echo")
    assert client.get("/health").json()["status"] == "ok"


def test_pii_never_reaches_model(monkeypatch):
    seen = {}
    fake_ollama(monkeypatch, "ok", seen)
    r = client.post("/v1/chat", json={"prompt": "Call 0771234567 re ID 63-123456 A 42"})
    assert r.status_code == 200
    assert "0771234567" not in seen["prompt"]
    assert "63-123456" not in seen["prompt"]
    body = r.json()
    assert body["redactions"] == {"ZW_NATIONAL_ID": 1, "ZW_PHONE": 1}
    assert "0771234567" not in body["sent_to_model"]
    assert all("original" not in e for e in body["entities"])


def test_rehydration_restores_values(monkeypatch):
    seen = {}
    fake_ollama(monkeypatch, "Dear citizen, we will call [ZW_PHONE_1] soon.", seen)
    r = client.post("/v1/chat", json={"prompt": "Phone is 0771234567"})
    assert r.json()["answer"] == "Dear citizen, we will call 0771234567 soon."


def test_echo_backend_needs_no_model(monkeypatch):
    monkeypatch.setattr(main, "BACKEND", "echo")
    r = client.post("/v1/chat", json={"prompt": "Phone 0771234567"})
    assert r.status_code == 200
    assert "0771234567" in r.json()["answer"]          # restored
    assert "0771234567" not in r.json()["sent_to_model"]


def test_ollama_down_gives_actionable_error(monkeypatch):
    fake_ollama(monkeypatch, "", {}, exc=httpx.ConnectError("refused"))
    r = client.post("/v1/chat", json={"prompt": "hi"})
    assert r.status_code == 503 and "Is it running" in r.json()["detail"]


def test_missing_model_gives_pull_hint(monkeypatch):
    fake_ollama(monkeypatch, "", {}, status=404)
    r = client.post("/v1/chat", json={"prompt": "hi"})
    assert r.status_code == 503 and "ollama pull" in r.json()["detail"]

def test_ollama_500_surfaces_its_error_message(monkeypatch):
    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json):
            req = httpx.Request("POST", url)
            return httpx.Response(500, json={"error": "model requires more system memory"}, request=req)

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)
    r = client.post("/v1/chat", json={"prompt": "hi"})
    assert r.status_code == 502
    assert "more system memory" in r.json()["detail"]

def test_gateway_sends_system_prompt_and_memory_limits(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json):
            seen.update(json)
            req = httpx.Request("POST", url)
            return httpx.Response(200, json={"response": "ok"}, request=req)

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)
    client.post("/v1/chat", json={"prompt": "hello"})
    assert "square brackets" in seen["system"]
    assert seen["options"]["num_ctx"] == main.NUM_CTX
    assert seen["options"]["num_predict"] == main.NUM_PREDICT