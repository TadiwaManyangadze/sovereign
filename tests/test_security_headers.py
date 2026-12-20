from fastapi.testclient import TestClient

from gateway import main


def test_every_response_carries_the_protective_headers():
    c = TestClient(main.app)
    for r in (c.get("/"), c.get("/healthz"), c.post("/v1/chat", json={"prompt": "Phone 0771234567"})):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["cache-control"] == "no-store"
        csp = r.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in csp and "default-src 'self'" in csp and "connect-src 'self'" in csp


def test_error_responses_are_protected_too():
    main.app.dependency_overrides.clear()
    r = TestClient(main.app).get("/auth/me")
    assert r.status_code == 401 and r.headers["x-frame-options"] == "DENY"


def test_hsts_is_sent_only_when_serving_https(monkeypatch):
    c = TestClient(main.app)
    assert "strict-transport-security" not in c.get("/").headers
    monkeypatch.setattr(main, "COOKIE_SECURE", True)
    assert c.get("/").headers["strict-transport-security"].startswith("max-age=")


def test_the_page_makes_no_requests_to_other_sites():
    html = TestClient(main.app).get("/").text
    for marker in ("http://", "https://", "//cdn", "<link rel=\"stylesheet\"", "<script src"):
        assert marker not in html, marker
