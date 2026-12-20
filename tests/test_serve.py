import pytest

from gateway.serve import plan


@pytest.fixture
def certs(tmp_path):
    c, k = tmp_path / "cert.pem", tmp_path / "key.pem"
    c.write_text("x"); k.write_text("x")
    return str(c), str(k)


def test_this_computer_only_may_use_plain_http():
    for host in ("127.0.0.1", "localhost", "::1"):
        assert plan(host, 8000, None, None)["cookie_secure"] is False


def test_the_network_requires_https():
    with pytest.raises(SystemExit) as e:
        plan("0.0.0.0", 8000, None, None)
    assert "without HTTPS" in str(e.value)
    with pytest.raises(SystemExit):
        plan("192.168.1.20", 8000, None, None)


def test_https_on_the_network_is_allowed_and_turns_on_secure_cookies(certs):
    cfg = plan("0.0.0.0", 8443, *certs)
    assert cfg["cookie_secure"] is True and cfg["ssl_certfile"] == certs[0]


def test_half_a_certificate_pair_is_refused(certs):
    with pytest.raises(SystemExit):
        plan("127.0.0.1", 8000, certs[0], None)
    with pytest.raises(SystemExit):
        plan("127.0.0.1", 8000, None, certs[1])


def test_missing_certificate_files_are_reported(tmp_path):
    with pytest.raises(SystemExit) as e:
        plan("127.0.0.1", 8000, str(tmp_path / "no.pem"), str(tmp_path / "no.key"))
    assert "not found" in str(e.value)


def test_the_explicit_override_exists_but_must_be_asked_for():
    assert plan("0.0.0.0", 8000, None, None, allow_insecure=True)["cookie_secure"] is False
