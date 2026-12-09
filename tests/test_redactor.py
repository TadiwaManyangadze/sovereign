from gateway.redactor import redact


def test_national_id_spaced():
    out, f = redact("My ID is 63-123456 A 42 please help")
    assert "63-123456" not in out
    assert f[0].kind == "ZW_NATIONAL_ID"


def test_national_id_compact():
    out, _ = redact("ID: 08-2345678K12")
    assert "[ZW_NATIONAL_ID_1]" in out


def test_phone_formats():
    for p in ["+263 77 123 4567", "0771234567", "077 123 4567", "+263712345678"]:
        out, f = redact(f"call {p} now")
        assert p not in out, p
        assert f[0].kind == "ZW_PHONE"


def test_email():
    out, f = redact("mail me at tendai@example.co.zw")
    assert out == "mail me at [EMAIL_1]"


def test_no_pii_unchanged():
    text = "What is the capital of Zimbabwe?"
    out, f = redact(text)
    assert out == text and f == []


def test_multiple_numbered():
    out, _ = redact("0771234567 and 0712345678")
    assert "[ZW_PHONE_1]" in out and "[ZW_PHONE_2]" in out


def test_year_not_flagged():
    out, f = redact("Born in 1998, moved in 2015.")
    assert f == []



def test_rehydrate_roundtrip():
    from gateway.redactor import rehydrate
    out, f = redact("Call 0771234567 or mail a@b.co.zw")
    assert rehydrate(out, f) == "Call 0771234567 or mail a@b.co.zw"