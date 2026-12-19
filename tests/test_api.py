import json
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


def _capture_request(monkeypatch):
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
    return seen


def test_gateway_sends_memory_limits_and_no_system_prompt_by_default(monkeypatch):
    seen = _capture_request(monkeypatch)
    client.post("/v1/chat", json={"prompt": "hello"})
    assert "system" not in seen
    assert seen["options"]["num_ctx"] == main.NUM_CTX
    assert seen["options"]["num_predict"] == main.NUM_PREDICT


def test_system_prompt_is_opt_in(monkeypatch):
    seen = _capture_request(monkeypatch)
    monkeypatch.setattr(main, "USE_SYSTEM_PROMPT", True)
    client.post("/v1/chat", json={"prompt": "hello"})
    assert "square brackets" in seen["system"]


def test_unused_placeholders_are_reported(monkeypatch):
    fake_ollama(monkeypatch, "Dear citizen, we will call [ZW_PHONE_1] soon.", {})
    r = client.post("/v1/chat", json={"prompt": "Tendai Moyo, phone 0771234567"})
    assert r.json()["unused_placeholders"] == ["[PERSON_1]"]
    last = json.loads(main.audit.path.read_text().splitlines()[-1])
    assert last["unused"] == 1


def test_nothing_unused_when_the_model_uses_every_placeholder(monkeypatch):
    fake_ollama(monkeypatch, "Call [ZW_PHONE_1] about [PERSON_1].", {})
    r = client.post("/v1/chat", json={"prompt": "Tendai Moyo, phone 0771234567"})
    assert r.json()["unused_placeholders"] == []


def _echoing_ollama(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json):
            seen["prompt"] = json["prompt"]
            req = httpx.Request("POST", url)
            return httpx.Response(200, json={"response": "Reply: " + json["prompt"]}, request=req)

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeClient)
    return seen


def test_surrogate_mode_hides_originals_and_restores_them(monkeypatch):
    monkeypatch.setattr(main, "MASKING", "surrogate")
    seen = _echoing_ollama(monkeypatch)
    r = client.post("/v1/chat", json={"prompt": "Write to Tendai Moyo, phone 0771234567"})
    for secret in ["Tendai", "Moyo", "0771234567"]:
        assert secret not in seen["prompt"]
        assert secret not in r.json()["sent_to_model"]
    assert r.json()["answer"] == "Reply: Write to Tendai Moyo, phone 0771234567"
    assert r.json()["unused_placeholders"] == []


def test_surrogate_mode_reports_details_the_model_dropped(monkeypatch):
    monkeypatch.setattr(main, "MASKING", "surrogate")
    fake_ollama(monkeypatch, "Thank you for your request.", {})
    r = client.post("/v1/chat", json={"prompt": "Write to Tendai Moyo, phone 0771234567"})
    assert r.json()["unused_placeholders"] == ["[PERSON_1]", "[ZW_PHONE_1]"]


def test_audit_log_records_the_masking_mode_and_no_stand_ins(monkeypatch):
    monkeypatch.setattr(main, "MASKING", "surrogate")
    seen = _echoing_ollama(monkeypatch)
    client.post("/v1/chat", json={"prompt": "Write to Tendai Moyo, phone 0771234567"})
    text = main.audit.path.read_text()
    assert '"masking":"surrogate"' in text
    for secret in ["Tendai", "Moyo", "0771234567", seen["prompt"]]:
        assert secret not in text


def test_obfuscated_phone_is_redacted_by_the_gateway(monkeypatch):
    seen = {}
    fake_ollama(monkeypatch, "ok", seen)
    r = client.post("/v1/chat", json={"prompt": "Call 0 7 7 1 2 3 4 5 6 7 today"})
    assert "[ZW_PHONE_1]" in seen["prompt"] and "1 2 3 4" not in seen["prompt"]
    assert r.json()["normalized_prompt"] == "Call 0771234567 today"


def test_normalisation_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(main, "NORMALIZE", False)
    fake_ollama(monkeypatch, "ok", {})
    r = client.post("/v1/chat", json={"prompt": "Call 0 7 7 1 2 3 4 5 6 7 today"})
    assert r.json()["redactions"] == {}


def test_preview_hides_details_without_calling_the_model_or_logging(monkeypatch):
    monkeypatch.setattr(main, "OLLAMA_URL", "http://127.0.0.1:1")   # nothing is listening
    r = client.post("/v1/preview", json={"prompt": "Call 0771234567 today"})
    assert r.status_code == 200
    body = r.json()
    assert body["sent_to_model"] == "Call [ZW_PHONE_1] today"
    assert body["redactions"] == {"ZW_PHONE": 1}
    assert not main.audit.path.exists()


def test_preview_offsets_point_into_the_normalised_prompt():
    r = client.post("/v1/preview", json={"prompt": "Ring 0 7 7 1 2 3 4 5 6 7 now"})
    body = r.json()
    e = body["entities"][0]
    assert body["normalized_prompt"][e["start"]:e["end"]] == "0771234567"
