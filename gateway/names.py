"""Person-name detection: gazetteer + context cues. No ML, no network.

Two signals, merged:
  1. Gazetteer: capitalised tokens found in data/zw_names.json (known first and
     last names, plus initials like "T.").
  2. Context cues: titles ("Mr", "Dr"), labels ("Name:", "Dear") and role nouns
     ("patient", "tenant") followed by capitalised words. This is how names that
     are NOT in the gazetteer get caught.

Known limits (measured in evals/, see README): unseen names with no cue are
missed; capitalised ordinary words after a cue can be over-captured.
"""
import json
import re
from pathlib import Path

_DATA = json.loads((Path(__file__).parent / "data" / "zw_names.json").read_text(encoding="utf-8"))
FIRST = {n.lower() for n in _DATA["first"]}
LAST = {n.lower() for n in _DATA["last"]}
NAMES = FIRST | LAST
AMBIGUOUS = {n.lower() for n in _DATA.get("ambiguous", [])}  # names that are also English words

_TOKEN = re.compile(r"(?<![A-Za-z])(?:[A-Z]\.|[A-Z][a-z]+)")
_CAP = r"[A-Z][a-z]+"
_NAME_BODY = rf"(?:[A-Z]\.\s*)?{_CAP}(?:\s+{_CAP}){{0,2}}"

_TITLE = r"(?:(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof|Hon)\b\.?\s+)"
_CUES = [
    re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof|Hon)\b\.?\s+({_NAME_BODY})"),
    re.compile(rf"\b(?:Full\s+name|Surname|First\s+name|Name|Dear)\s*:?\s*{_TITLE}?({_NAME_BODY})"),
    re.compile(rf"\b(?i:patient|applicant|complainant|tenant|beneficiary|guardian|employee)\s+{_TITLE}?({_NAME_BODY})"),
    re.compile(r"(?<![A-Za-z.])((?:[A-Z]\.\s+)+[A-Z][a-z]+)"),   # "T. Moyo", "B. Gumbo"
]
# Capitalised words that follow a cue but are not names.
_STOP = {"sir", "madam", "sirs", "all", "team", "colleagues", "customer", "client",
         "records", "services", "department", "office", "council", "ministry", "hospital",
         "clinic", "information", "data", "details", "name", "number", "form", "support",
         "please", "kindly", "thanks", "regards", "hello", "street", "road", "avenue", "drive",
         "crescent", "close", "lane", "school", "primary", "secondary", "high",
         "mr", "mrs", "ms", "miss", "mx", "dr", "prof", "hon", "dear",
         "patient", "applicant", "complainant", "tenant", "beneficiary", "guardian",
         "employee", "resident"}


def _ok(word: str) -> bool:
    return (len(word) == 2 and word.endswith(".")) or word.lower() in NAMES


def _sentence_start(text: str, pos: int) -> bool:
    """True if `pos` begins the text or a sentence (so a capital there proves nothing)."""
    before = text[:pos].rstrip()
    return not before or before[-1] in ".!?\n"


def _gazetteer_spans(text: str) -> list[tuple[int, int]]:
    toks = [(m.start(), m.end(), m.group()) for m in _TOKEN.finditer(text)]
    runs, cur = [], []
    for t in toks:
        if cur and text[cur[-1][1]:t[0]] == " " and _ok(t[2]):
            cur.append(t)
        elif _ok(t[2]):
            if cur:
                runs.append(cur)
            cur = [t]
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)

    spans = []
    for run in runs:
        while run and len(run[-1][2]) == 2:      # trim trailing initials
            run = run[:-1]
        if not run or not any(len(t[2]) > 2 and t[2].lower() in NAMES for t in run):
            continue
        start, end = run[0][0], run[-1][1]
        nxt = next((t for t in toks if t[0] > end), None)
        if (nxt and text[end:nxt[0]] == " " and len(nxt[2]) > 2
                and nxt[2].lower() not in NAMES and nxt[2].lower() not in _STOP):
            end = nxt[1]                          # "Tendai Zimuto": surname not in list
        prv = next((t for t in reversed(toks) if t[1] <= start), None)
        if (prv and text[prv[1]:start] == " " and len(prv[2]) > 2 and len(run[0][2]) > 2
                and prv[2].lower() not in NAMES and prv[2].lower() not in _STOP
                and not _sentence_start(text, prv[0])):
            start = prv[0]                        # "Anesu Dube": first name not in list
        if len(run) == 1 and run[0][2].lower() in AMBIGUOUS and (start, end) == (run[0][0], run[0][1]):
            continue                              # lone "Memory"/"Blessing": need a cue
        spans.append((start, end))

    # "Surname, Firstname"
    merged, i = [], 0
    while i < len(spans):
        s, e = spans[i]
        if (i + 1 < len(spans) and text[e:spans[i + 1][0]] == ", "
                and text[s:e].lower() in LAST and text[spans[i + 1][0]:spans[i + 1][1]].split()[0].lower() in FIRST):
            merged.append((s, spans[i + 1][1]))
            i += 2
        elif text[s:e].lower() in LAST and text[e:e + 2] == ", ":
            m = re.match(rf"({_CAP})\b", text[e + 2:])
            if m and m.group(1).lower() not in _STOP and m.group(1).lower() not in NAMES:
                merged.append((s, e + 2 + m.end(1)))   # "Mhlanga, Sipho" with Sipho unseen
            else:
                merged.append((s, e))
            i += 1
        else:
            merged.append((s, e))
            i += 1
    out = []
    for s, e in merged:
        if text[s:e].lower() in FIRST and text[max(0, s - 2):s] == ", ":
            m = re.search(rf"({_CAP}), $", text[:s])
            if (m and m.group(1).lower() not in _STOP and m.group(1).lower() not in NAMES
                    and not _sentence_start(text, m.start(1))):
                s = m.start(1)                    # "Banda, Chipo": surname not in list
        out.append((s, e))
    return out


def _cue_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for pat in _CUES:
        for m in pat.finditer(text):
            if m.group(1).split()[0].lower() in _STOP:
                continue
            spans.append((m.start(1), m.end(1)))
    return spans


def find_names(text: str) -> list[tuple[int, int]]:
    """Return merged, non-overlapping (start, end) spans of person names."""
    spans = sorted(_gazetteer_spans(text) + _cue_spans(text))
    out: list[tuple[int, int]] = []
    for s, e in spans:
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out