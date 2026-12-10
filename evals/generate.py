"""Generate a synthetic, labelled prompt dataset for evaluating PII redaction.

Seeded and deterministic. All data is fabricated: no real people, no real IDs.

IMPORTANT LIMITS (also stated in the README):
  * The ID format is an ASSUMPTION (dd-dddddd[d] L dd), not an official spec.
  * Phone/ID formats here were written by the same person who wrote the regexes,
    so recall on those types is optimistic. Noisy variants are included on purpose.
  * Synthetic text is cleaner than real clerk prompts.
"""
import argparse
import json
import random
import re
from pathlib import Path

FIRST = ["Tendai", "Rudo", "Farai", "Tapiwa", "Chipo", "Tatenda", "Nyasha", "Kudakwashe",
         "Rutendo", "Tafadzwa", "Memory", "Blessing", "Privilege", "Simbarashe", "Ruvimbo",
         "Tinashe", "Vimbai", "Anesu", "Chiedza", "Takudzwa", "Sipho", "Thandiwe", "Nomsa",
         "Bongani", "Sibusiso", "Nokuthula", "Themba", "Lindiwe", "Mthokozisi", "Zodwa",
         "Nkosana", "Siphiwe"]
LAST = ["Moyo", "Ndlovu", "Sibanda", "Mutasa", "Chikwanha", "Mhlanga", "Ncube", "Dube",
        "Nyathi", "Mpofu", "Chigumba", "Makoni", "Mukamuri", "Zimuto", "Gumbo", "Marufu",
        "Chirwa", "Mudzingwa", "Muchena", "Banda"]
SUBURBS = ["Budiriro", "Mbare", "Highfield", "Glen Norah", "Borrowdale", "Mabelreign",
           "Chitungwiza", "Luveve", "Pelandaba", "Mkoba", "Sakubva", "Dangamvura",
           "Mbizo", "Amaveni", "Redcliff", "Hatfield", "Waterfalls", "Njube"]
EMAIL_DOMAINS = ["gmail.com", "yahoo.com", "council.gov.zw", "clinic.co.zw", "school.ac.zw"]

PII_TEMPLATES = [
    "Write a short letter to {PERSON}, ID {ID}, phone {PHONE}, about his stand application.",
    "Draft a reply to {PERSON} ({EMAIL}) confirming the water bill query.",
    "Summarise: patient {PERSON} can be reached on {PHONE} or {EMAIL}. National ID {ID}.",
    "Please check the housing waiting list for {PERSON}, resident of {ADDRESS}.",
    "Rewrite this politely: {PERSON} from {ADDRESS} has not paid rates, call {PHONE}.",
    "Prepare a referral note for {PERSON}, ID {ID}, living at {ADDRESS}.",
    "Translate to Shona: Please contact {PERSON} on {PHONE} regarding the clinic appointment.",
    "Complaint received from {EMAIL}. The complainant ({PERSON}) lives at {ADDRESS}.",
    "Format this record: Name: {PERSON}; ID: {ID}; Tel: {PHONE}; Email: {EMAIL}.",
    "Draft an SMS to {PHONE} telling {PERSON} the permit is ready for collection.",
    "Employee {PERSON}, ID {ID}, is requesting leave. Contact {PHONE}.",
    "Explain why the application of {PERSON} at {ADDRESS} was rejected.",
    "Ask {EMAIL} to resubmit the form, and note that the ID {ID} was unreadable.",
    "The school bursar needs a reminder for {PERSON}, guardian phone {PHONE}.",
]
BENIGN_TEMPLATES = [
    "What documents are needed to register a vehicle in Zimbabwe?",
    "Explain the difference between a lease and a title deed.",
    "Write a polite notice that the office closes at 16:00 on {DATE}.",
    "Summarise the council budget: total {AMOUNT}, of which roads {AMOUNT}.",
    "Draft a reminder about invoice {INVREF} due on {DATE}.",
    "List steps for reporting a burst pipe. Reference {INVREF}.",
    "The vehicle {PLATE} was booked in on {DATE}. Write a service note.",
    "Explain how to apply for a birth certificate.",
    "Write a short announcement about the clean-up campaign on {DATE}.",
    "Convert {AMOUNT} into a sentence for the minutes.",
    "How do I write a formal complaint letter to a Rural District Council?",
    "Give a checklist for a clinic stock take. Report ref {INVREF}.",
]
# Deliberate look-alike: same shape as an ID but is a receipt reference.
LOOKALIKE_TEMPLATES = [
    "Receipt reference {LOOKALIKE} was issued on {DATE}. Summarise the payment terms.",
    "Please file under case code {LOOKALIKE} and confirm {AMOUNT}.",
]


def _person(r):
    first, last = r.choice(FIRST), r.choice(LAST)
    style = r.random()
    if style < 0.6:
        return f"{first} {last}"
    if style < 0.75:
        return f"{last}, {first}"
    if style < 0.9:
        return f"{first[0]}. {last}"
    return last  # surname only


def _id(r):
    d1, d2 = f"{r.randint(1, 86):02d}", f"{r.randint(1, 86):02d}"
    digits = "".join(str(r.randint(0, 9)) for _ in range(r.choice([6, 7])))
    letter = r.choice("ABCDEFGHJKLMNPQRSTVWXYZ")
    if r.random() < 0.15:
        letter = letter.lower()
    style = r.choice(["{a}-{b} {c} {d}", "{a}-{b}{c}{d}", "{a} {b} {c} {d}", "{a}-{b}-{c}-{d}"])
    return style.format(a=d1, b=digits, c=letter, d=d2)


def _phone(r):
    prefix = r.choice(["71", "73", "77", "78"])
    rest = "".join(str(r.randint(0, 9)) for _ in range(7))
    a, b = rest[:3], rest[3:]
    style = r.random()
    if style < 0.25:
        return f"0{prefix}{a}{b}"
    if style < 0.45:
        return f"0{prefix} {a} {b}"
    if style < 0.65:
        return f"+263 {prefix} {a} {b}"
    if style < 0.78:
        return f"+263{prefix}{a}{b}"
    if style < 0.86:
        return f"0{prefix}-{a}-{b}"
    if style < 0.92:
        return f"00263{prefix}{a}{b}"
    if style < 0.96:
        return f"0{prefix} {rest[:4]} {rest[4:]}"  # odd grouping (noise)
    return f"O{prefix}{a}{b}"  # letter O typo (noise)


def _email(r):
    first, last = r.choice(FIRST).lower(), r.choice(LAST).lower()
    local = r.choice([f"{first}.{last}", f"{first}{last}", f"{first[0]}{last}", f"{last}{r.randint(1, 99)}"])
    return f"{local}@{r.choice(EMAIL_DOMAINS)}"


def _address(r):
    sub = r.choice(SUBURBS)
    style = r.random()
    if style < 0.4:
        return f"House No. {r.randint(1, 9999)}, {sub} {r.randint(1, 7)}"
    if style < 0.7:
        return f"Stand {r.randint(1, 999)}, {sub}"
    return f"{r.randint(1, 300)} {r.choice(['Samora Machel', 'Josiah Tongogara', 'Robert Mugabe', 'Fife', 'Main'])} Street, {sub}"


def _date(r):
    return r.choice([f"{r.randint(1, 28)}/{r.randint(1, 12)}/{r.randint(2023, 2026)}",
                     f"{r.randint(2023, 2026)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}",
                     f"{r.randint(1, 28)} March {r.randint(2023, 2026)}"])


def _amount(r):
    return r.choice([f"${r.randint(10, 99999)}", f"USD {r.randint(1000, 5000000):,}", f"ZWG {r.randint(100, 99999)}"])


def _invref(r):
    return r.choice([f"INV-{r.randint(2023, 2026)}-{r.randint(1, 999999):06d}",
                     f"REF{r.randint(100000, 99999999)}"])


def _plate(r):
    return f"{''.join(r.choice('ABCDEFGHJKLMNPRSTUVWXYZ') for _ in range(3))} {r.randint(1000, 9999)}"


def _lookalike(r):
    return f"{r.randint(10, 99)}-{r.randint(100000, 9999999)} {r.choice('ABCDEFGHJK')} {r.randint(10, 99)}"


GEN = {"PERSON": _person, "ID": _id, "PHONE": _phone, "EMAIL": _email, "ADDRESS": _address,
       "DATE": _date, "AMOUNT": _amount, "INVREF": _invref, "PLATE": _plate, "LOOKALIKE": _lookalike}
KIND = {"PERSON": "PERSON", "ID": "ZW_NATIONAL_ID", "PHONE": "ZW_PHONE",
        "EMAIL": "EMAIL", "ADDRESS": "ADDRESS"}  # only these are gold PII


def fill(template, r):
    out, ents, last = [], [], 0
    pos = 0
    for m in re.finditer(r"\{([A-Z]+)\}", template):
        out.append(template[last:m.start()])
        pos += m.start() - last
        value = GEN[m.group(1)](r)
        if m.group(1) in KIND:
            ents.append({"kind": KIND[m.group(1)], "start": pos, "end": pos + len(value)})
        out.append(value)
        pos += len(value)
        last = m.end()
    out.append(template[last:])
    return "".join(out), ents


def build(n, seed):
    r = random.Random(seed)
    rows = []
    for i in range(n):
        p = r.random()
        if p < 0.70:
            tpl, group = r.choice(PII_TEMPLATES), "pii"
        elif p < 0.92:
            tpl, group = r.choice(BENIGN_TEMPLATES), "benign"
        else:
            tpl, group = r.choice(LOOKALIKE_TEMPLATES), "lookalike"
        text, ents = fill(tpl, r)
        for e in ents:
            assert text[e["start"]:e["end"]]
        rows.append({"id": i, "group": group, "text": text, "entities": ents})
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="evals/data/synthetic.jsonl")
    a = ap.parse_args()
    rows = build(a.n, a.seed)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    n_ent = sum(len(r["entities"]) for r in rows)
    print(f"wrote {len(rows)} prompts, {n_ent} gold entities -> {a.out}")