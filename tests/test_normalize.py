import pytest

from gateway.normalize import normalize
from gateway.redactor import redact

ZW = "\u200b"


@pytest.mark.parametrize("text,secret", [
    ("call 0 7 7 1 2 3 4 5 6 7 now", "1234567"),
    ("call 077.123.4567 now", "123.4567"),
    ("call ０７７１２３４５６７ now", "１２３"),
    (f"call 077{ZW}123{ZW}4567 now", "123"),
    ("call zero seven seven one two three four five six seven now", "seven seven"),
    ("ID 63.123456.A.42 here", "123456"),
    (f"ID 6{ZW}3 123456 A 42 here", "123456"),
    ("mail tendai.moyo [at] gmail.com", "tendai"),
    ("mail tendai dot moyo at gmail dot com", "tendai"),
    (f"mail ten{ZW}dai.moyo@gmail.com", "moyo"),
    (f"ask Ten{ZW}dai Moyo", "Moyo"),
    ("ask T\u0435nd\u0430i M\u043eyo", "Moyo"),
])
def test_obfuscated_details_are_redacted_after_normalisation(text, secret):
    out, findings = redact(normalize(text))
    assert findings, text
    assert secret not in out, (text, out)


def test_ordinary_text_is_unchanged():
    for t in ["What documents are needed to register a vehicle?",
              "Meet at the dot com bubble talk. Call me at noon.",
              "Items 1 2 3 and the list 4 5 6.",
              "Привет, как дела?",
              "Memory usage is high."]:
        assert normalize(t) == t


def test_not_every_at_dot_phrase_becomes_an_email():
    assert "@" not in normalize("see you at the dot com")


def test_mixed_script_fix_leaves_pure_cyrillic_words_alone():
    assert normalize("Привет") == "Привет"


def test_normalisation_is_idempotent():
    t = "call 0 7 7 1 2 3 4 5 6 7 or mail a dot b at gmail dot com"
    assert normalize(normalize(t)) == normalize(t)