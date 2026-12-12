"""Realistic stand-ins for personal data: an alternative to [PLACEHOLDER] tokens.

Small models tend to ignore or drop bracketed tokens like [PERSON_1] (measured in
evals/results). Replacing "Tendai Moyo" with a different, plausible name and
"0771234567" with a different, plausible phone number lets the model treat them as
ordinary text. After generation the stand-ins are swapped back for the originals.

Privacy properties (all tested):
  * no original value, and no word of an original name, appears in the masked text
  * stand-ins are random and not derived from the originals
  * the mapping lives only for one request
Limits: structure is preserved (phone length, ID layout, "Surname, First" order), and a
model that rewrites a stand-in cannot be restored. Names are drawn from a small pool.
"""
import random
import re
import secrets
import string
from dataclasses import dataclass, field

from gateway.names import FIRST as KNOWN_FIRST

FIRST = ["Farai", "Nyasha", "Chido", "Tafara", "Kuda", "Rufaro", "Tawanda", "Simba", "Anotida",
         "Ropafadzo", "Tanaka", "Ruva", "Munashe", "Shamiso", "Tonderai", "Vimbai", "Chenai",
         "Panashe", "Kundai", "Mazvita", "Thabo", "Lungile", "Nandi", "Sizwe", "Zanele",
         "Mandla", "Busisiwe", "Ayanda", "Thulani", "Nobuhle", "Gift", "Prosper", "Loveness",
         "Tinotenda", "Rumbidzai", "Fadzai", "Tapiwa", "Blessed", "Joyce", "Brian"]
LAST = ["Madziva", "Chuma", "Bhebhe", "Kanyemba", "Zhou", "Mavhunga", "Hlabangana", "Marimo",
        "Mushonga", "Tshuma", "Gwatidzo", "Mlambo", "Chiwenga", "Maphosa", "Nkomo", "Masiya",
        "Rusere", "Mangwana", "Khumalo", "Mazarura", "Dhliwayo", "Bvuma", "Sithole", "Chimedza",
        "Mapuranga", "Mahlangu", "Takawira", "Gondo", "Ngwenya", "Chikore"]
SUBURBS = ["Cranborne", "Kopje", "Sunninghill", "Rhodesville", "Greendale", "Marimba", "Tafara",
           "Hillside", "Queensdale", "Parktown", "Riverside", "Sunridge", "Eastlea", "Belvedere",
           "Southerton", "Avondale", "Lochinvar", "Newlands"]
STREETS = ["Jacaranda", "Msasa", "Baobab", "Acacia", "Mopane", "Kudu", "Eland", "Sable",
           "Marula", "Flamboyant", "Protea", "Mahogany"]
OPERATORS = ["71", "73", "77", "78"]
ID_LETTERS = "ABCDEFGHJKLMNPQRSTVWXYZ"

_HOUSE = re.compile(r"(House\s+No\.?|House|Stand|Plot|Lot)(\s*)(\d+)([A-Za-z]?),(\s*)"
                    r"([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)(\s\d{1,2})?")
_STREET = re.compile(r"(\d{1,4})(\s+)((?:[A-Z][a-z]+\s){1,3})"
                     r"(Street|Avenue|Road|Drive|Crescent|Close|Lane)(?:(,\s*)([A-Z][a-z]+(?:\s[A-Z][a-z]+)?))?")


@dataclass
class Mapping:
    kind: str
    label: str                 # e.g. "[PERSON_1]", used only for reports
    original: str
    surrogate: str
    parts: list = field(default_factory=list)   # [(surrogate_word, original_word)] for names


def _free(name, banned):
    return all(w.lower() not in banned for w in re.findall(r"[A-Za-z]+", name))


def _pick(pool, rng, banned):
    choices = [n for n in pool if _free(n, banned)] or pool
    n = rng.choice(choices)
    banned.update(w.lower() for w in re.findall(r"[A-Za-z]+", n))
    return n


def _person(orig, rng, banned):
    s = orig.strip()
    if re.fullmatch(r"[A-Z]\.\s+[A-Z][a-z]+", s):
        return f"{rng.choice(string.ascii_uppercase)}. {_pick(LAST, rng, banned)}"
    if re.fullmatch(r"[A-Z][a-z]+,\s*[A-Z][a-z]+", s):
        return f"{_pick(LAST, rng, banned)}, {_pick(FIRST, rng, banned)}"
    toks = s.split()
    if len(toks) == 1:
        pool = FIRST if toks[0].lower() in KNOWN_FIRST else LAST
        return _pick(pool, rng, banned)
    out = []
    for i, t in enumerate(toks):
        if re.fullmatch(r"[A-Z]\.", t):
            out.append(f"{rng.choice(string.ascii_uppercase)}.")
        else:
            out.append(_pick(LAST if i == len(toks) - 1 else FIRST, rng, banned))
    return " ".join(out)


def _phone(orig, rng):
    m = re.fullmatch(r"(\+263|00263|0)([\s-]?)(7[1-9])(.*)", orig, re.S)
    for _ in range(50):
        if m:
            pre, sep, _op, rest = m.groups()
            cand = pre + sep + rng.choice(OPERATORS) + "".join(
                rng.choice(string.digits) if c.isdigit() else c for c in rest)
        else:
            cand = "".join(rng.choice(string.digits) if c.isdigit() else c for c in orig)
        if cand != orig:
            return cand
    return cand


def _national_id(orig, rng):
    for _ in range(50):
        cand = "".join(
            rng.choice(string.digits) if c.isdigit()
            else (rng.choice(ID_LETTERS) if c.isupper() else rng.choice(ID_LETTERS).lower()) if c.isalpha()
            else c for c in orig)
        if cand != orig:
            return cand
    return cand


def _email(rng, banned):
    return f"{_pick(FIRST, rng, banned).lower()}.{_pick(LAST, rng, banned).lower()}{rng.randint(1, 99)}@example.org"


def _address(orig, rng, banned):
    m = _HOUSE.fullmatch(orig)
    if m:
        kw, sp, num, suf, sp2, _sub, tail = m.groups()
        lo = 10 ** (len(num) - 1) if len(num) > 1 else 1
        new_num = rng.randint(lo, 10 ** len(num) - 1)
        tail_new = f" {rng.randint(1, 7)}" if tail else ""
        return f"{kw}{sp}{new_num}{suf},{sp2}{_pick(SUBURBS, rng, banned)}{tail_new}"
    m = _STREET.fullmatch(orig)
    if m:
        _num, sp, _name, kind, comma, sub = m.groups()
        tail = f"{comma}{_pick(SUBURBS, rng, banned)}" if sub else ""
        return f"{rng.randint(1, 300)}{sp}{_pick(STREETS, rng, banned)} {kind}{tail}"
    return f"Stand {rng.randint(10, 999)}, {_pick(SUBURBS, rng, banned)}"


def _make(kind, orig, rng, banned):
    if kind == "PERSON":
        return _person(orig, rng, banned)
    if kind == "ZW_PHONE":
        return _phone(orig, rng)
    if kind == "ZW_NATIONAL_ID":
        return _national_id(orig, rng)
    if kind == "EMAIL":
        return _email(rng, banned)
    if kind == "ADDRESS":
        return _address(orig, rng, banned)
    return _national_id(orig, rng)


def _words(s):
    return re.findall(r"[A-Za-z]{3,}", s)


def apply_surrogates(text, findings, seed=None):
    """Return (masked_text, mappings). `findings` come from gateway.redactor.redact()."""
    rng = random.Random(seed if seed is not None else secrets.randbits(64))
    banned = {w.lower() for w in re.findall(r"[A-Za-z]+", text)}   # never reuse a word from the prompt
    out, last, maps = [], 0, []
    for f in sorted(findings, key=lambda f: f.start):
        orig = text[f.start:f.end]
        sur = _make(f.kind, orig, rng, banned)
        parts = []
        if f.kind == "PERSON":
            sw, ow = _words(sur), _words(orig)
            if len(sw) == len(ow):
                parts = list(zip(sw, ow))
        out.append(text[last:f.start])
        out.append(sur)
        last = f.end
        maps.append(Mapping(f.kind, f.placeholder, orig, sur, parts))
    out.append(text[last:])
    return "".join(out), maps


def _boundary(token):
    return r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9])"


def restore(text, maps):
    """Swap stand-ins (and name parts such as a bare first name) back to the originals."""
    table = {}
    for m in maps:
        table[m.surrogate] = m.original
    for m in maps:
        for s, o in m.parts:
            table.setdefault(s, o)
    if not table:
        return text
    pat = re.compile("|".join(_boundary(k) for k in sorted(table, key=len, reverse=True)))
    return pat.sub(lambda mo: table[mo.group(0)], text)


def restorable(m, output):
    """Can this detail be restored from the model's output (full stand-in or a name part)?"""
    if m.surrogate in output:
        return True
    return any(re.search(_boundary(s), output) for s, _ in m.parts)