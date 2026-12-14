import re

import pytest

from gateway.redactor import redact
from gateway.surrogates import apply_surrogates, restorable, restore

TEXT = ("Write to Tendai Moyo, ID 63-123456 A 42, phone 0771234567, email "
        "tendai.moyo@gmail.com, living at House No. 4521, Budiriro 5.")


def mask(text=TEXT, seed=1):
    _, f = redact(text)
    return apply_surrogates(text, f, seed)


def test_no_original_value_reaches_the_model():
    masked, _ = mask()
    for secret in ["Tendai", "Moyo", "63-123456", "0771234567", "tendai.moyo", "4521", "Budiriro"]:
        assert secret not in masked


def test_every_detail_is_replaced_by_something_different():
    _, maps = mask()
    assert len(maps) == 5
    assert all(m.surrogate != m.original for m in maps)


def test_roundtrip_restores_the_prompt_exactly():
    masked, maps = mask()
    assert restore(masked, maps) == TEXT


def test_seeded_masking_is_repeatable_and_unseeded_is_random():
    assert mask(seed=7)[0] == mask(seed=7)[0]
    _, f = redact(TEXT)
    assert apply_surrogates(TEXT, f)[0] != apply_surrogates(TEXT, f)[0]


def test_formats_are_preserved():
    _, maps = mask()
    by = {m.kind: m for m in maps}
    assert re.fullmatch(r"\d{2}-\d{6} [A-Z] \d{2}", by["ZW_NATIONAL_ID"].surrogate)
    assert re.fullmatch(r"07[1378]\d{7}", by["ZW_PHONE"].surrogate)
    assert by["EMAIL"].surrogate.endswith("@example.org")
    assert by["ADDRESS"].surrogate.startswith("House No. ") and re.search(r" \d$", by["ADDRESS"].surrogate)


def test_phone_formats_keep_their_shape():
    for p in ["+263 77 123 4567", "077 123 4567", "0782 345 678", "+263771234567"]:
        _, maps = mask(f"call {p} now")
        s = maps[0].surrogate
        assert [c.isdigit() for c in s].count(True) == [c.isdigit() for c in p].count(True)
        assert re.sub(r"\d", "9", s)[:5] == re.sub(r"\d", "9", p)[:5] and s != p


def test_two_people_get_two_different_stand_ins_with_no_shared_words():
    text = "Letter to Tendai Moyo and Rudo Ncube."
    masked, maps = mask(text)
    a, b = [set(re.findall(r"[A-Za-z]+", m.surrogate)) for m in maps]
    assert a.isdisjoint(b)
    assert restore(masked, maps) == text


@pytest.mark.parametrize("name", ["T. Moyo", "Moyo, Tendai", "Moyo"])
def test_name_shapes_are_kept(name):
    text = f"Contact {name} today"
    masked, maps = mask(text)
    sur = maps[0].surrogate
    assert re.sub(r"[A-Za-z]+", "W", sur) == re.sub(r"[A-Za-z]+", "W", name)
    assert restore(masked, maps) == text


def test_restore_handles_a_bare_first_name_and_possessive():
    masked, maps = mask("Write to Tendai Moyo about the stand.")
    first, last = maps[0].surrogate.split()
    answer = f"Dear {first}, thank you. {last}'s application was received."
    assert restore(answer, maps) == "Dear Tendai, thank you. Moyo's application was received."


def test_restore_is_a_single_pass_so_replacements_are_never_rewritten():
    _, maps = mask("Tendai Moyo, phone 0771234567")
    maps[0].parts = [(maps[0].surrogate.split()[0], "Rudo")]   # force an overlap with another original
    answer = f"{maps[0].surrogate.split()[0]} and {maps[1].surrogate}"
    assert restore(answer, maps) == f"Rudo and {maps[1].original}"


def test_restorable_detects_full_part_and_missing():
    _, maps = mask("Write to Tendai Moyo about the stand.")
    m = maps[0]
    first = m.surrogate.split()[0]
    assert restorable(m, f"Dear {m.surrogate}")
    assert restorable(m, f"Dear {first},")
    assert not restorable(m, "Dear sir,")


def test_no_findings_means_no_change():
    masked, maps = mask("What documents are needed to register a vehicle?")
    assert maps == [] and masked == "What documents are needed to register a vehicle?"


def test_masked_text_never_contains_an_original_across_many_seeds():
    _, f = redact(TEXT)
    for seed in range(200):
        masked, _ = apply_surrogates(TEXT, f, seed)
        for secret in ["Tendai", "Moyo", "63-123456", "0771234567", "tendai.moyo", "4521", "Budiriro"]:
            assert secret not in masked, (seed, secret)