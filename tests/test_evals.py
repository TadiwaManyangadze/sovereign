from evals.evaluate import score
from evals.generate import build


def test_generation_is_deterministic():
    assert build(60, 7) == build(60, 7)
    assert build(60, 7) != build(60, 8)


def test_gold_spans_point_at_real_text():
    for row in build(200, 1):
        for e in row["entities"]:
            assert 0 <= e["start"] < e["end"] <= len(row["text"])
            if e["kind"] == "ZW_PHONE":
                assert any(c.isdigit() for c in row["text"][e["start"]:e["end"]])


def test_scorer_exact_match_and_no_leak():
    rows = [{"id": 0, "group": "pii", "text": "call 0771234567 now",
             "entities": [{"kind": "ZW_PHONE", "start": 5, "end": 15}]}]
    res = score(rows)
    assert res["table"]["ZW_PHONE"]["recall"] == 1.0 and res["leak"] == 0.0 and res["total"] == 1


def test_scorer_counts_a_miss_as_leak():
    rows = [{"id": 0, "group": "pii", "text": "ask Tendai Moyo today",
             "entities": [{"kind": "PERSON", "start": 4, "end": 15}]}]
    res = score(rows, detect=lambda t: [])
    assert res["table"]["PERSON"]["recall"] == 0.0 and res["leak"] == 1.0


def test_partial_redaction_counts_as_leak():
    rows = [{"id": 0, "group": "pii", "text": "ask Tendai Moyo today",
             "entities": [{"kind": "PERSON", "start": 4, "end": 15}]}]
    res = score(rows, detect=lambda t: [("PERSON", 4, 10)])  # only "Tendai" covered
    assert res["leak"] == 1.0


def test_benign_prompts_trigger_no_false_positives():
    benign = [r for r in build(500, 42) if r["group"] == "benign"]
    assert score(benign)["fp_by_group"].get("benign", 0) == 0