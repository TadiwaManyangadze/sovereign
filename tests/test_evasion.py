from evals.evasion import build, canon, leaked, run

DEFENDED = ["spaced_digits", "dotted", "fullwidth_digits", "zero_width", "spelled_words",
            "bracket_at", "spelled_at_dot", "homoglyph"]
KNOWN_GAPS = [("ZW_PHONE", "base64"), ("PERSON", "all_caps"), ("PERSON", "lowercase")]


def test_corpus_is_deterministic():
    assert build(5, 1) == build(5, 1)
    assert build(5, 1) != build(5, 2)


def test_plain_controls_never_leak_with_the_defence_on():
    for (kind, tech), (leaks, n) in run(build(10), "on").items():
        if tech == "plain":
            assert leaks == 0, (kind, tech)


def test_defence_closes_the_documented_techniques():
    for (kind, tech), (leaks, n) in run(build(10), "on").items():
        if tech in DEFENDED:
            assert leaks == 0, (kind, tech, leaks, n)


def test_known_gaps_are_still_gaps():
    """If one of these fails you fixed a gap: move it to DEFENDED and update the README."""
    stats = run(build(10), "on")
    for key in KNOWN_GAPS:
        leaks, n = stats[key]
        assert leaks == n, key


def test_the_defence_makes_a_measurable_difference():
    off = sum(l for (k, t), (l, n) in run(build(10), "off").items() if t != "plain")
    on = sum(l for (k, t), (l, n) in run(build(10), "on").items() if t != "plain")
    assert on < off / 2


def test_leak_checker_sees_through_obfuscation():
    row = {"kind": "ZW_PHONE", "secret": "0771234567", "token": "x"}
    assert leaked("call zero seven seven one two three four five six seven", row)
    assert leaked("call 0 7 7 1 2 3 4 5 6 7", row)
    assert not leaked("call [ZW_PHONE_1]", row)
    assert canon("\uff10\uff17") == "07"