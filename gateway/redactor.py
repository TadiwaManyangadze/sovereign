"""Regex-based PII redaction for Zimbabwean data formats (v0.3).

Layer 1 of the redaction pipeline. Names come from gateway/names.py;
addresses are pattern-based (House No./Stand/Street forms only).
"""
import re
from dataclasses import dataclass

from gateway.names import find_names

# Order matters: earlier entries win when spans overlap.
PATTERNS = [
    # e.g. 63-123456 A 42  /  63-1234567-K-42
     ("ZW_NATIONAL_ID", re.compile(r"\b\d{2}[-\s.]?\d{6,7}[-\s.]?[A-Za-z][-\s.]?\d{2}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    # +263 77 123 4567 / 0771234567 / 0782 345 678 (any grouping of the 7 digits)
    ("ZW_PHONE", re.compile(r"(?<!\d)(?:\+263|00263|0)[\s.-]?7[1-9](?:[\s.-]?\d){7}(?!\d)")),
    # House No. 4521, Budiriro 5  /  Stand 102, Borrowdale
    ("ADDRESS", re.compile(
        r"\b(?:House\s+No\.?|House|Stand|Plot|Lot)\s*\d+[A-Za-z]?,\s*[A-Z][a-z]+(?:\s[A-Z][a-z]+)?(?:\s\d{1,2})?")),
    # 23 Fife Street, Hillside
    ("ADDRESS", re.compile(
        r"\b\d{1,4}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|Avenue|Road|Drive|Crescent|Close|Lane)"
        r"(?:,\s*[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)?")),
]


@dataclass
class Finding:
    kind: str
    start: int
    end: int
    placeholder: str = ""
    original: str = ""  # raw value: keep in memory only, never log or return it


def redact(text: str) -> tuple[str, list[Finding]]:
    """Return (redacted_text, findings). Placeholders look like [ZW_PHONE_1]."""
    findings: list[Finding] = []
    taken: list[tuple[int, int]] = []

    candidates = [(kind, m.start(), m.end())
                  for kind, pattern in PATTERNS for m in pattern.finditer(text)]
    candidates += [("PERSON", s, e) for s, e in find_names(text)]  # lowest priority

    for kind, s, e in candidates:
        if any(s < te and e > ts for ts, te in taken):
            continue  # overlaps an earlier, higher-priority match
        taken.append((s, e))
        findings.append(Finding(kind, s, e))

    findings.sort(key=lambda f: f.start)
    counters: dict[str, int] = {}
    out, last = [], 0
    for f in findings:
        counters[f.kind] = counters.get(f.kind, 0) + 1
        out.append(text[last:f.start])
        f.placeholder = f"[{f.kind}_{counters[f.kind]}]"
        f.original = text[f.start:f.end]
        out.append(f.placeholder)
        last = f.end
    out.append(text[last:])
    return "".join(out), findings


def rehydrate(text: str, findings: list[Finding]) -> str:
    """Put the original values back into the model's answer.

    Lives only for the duration of one request: the mapping is never stored.
    """
    for f in findings:
        text = text.replace(f.placeholder, f.original)
    return text