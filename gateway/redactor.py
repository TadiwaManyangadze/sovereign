"""Regex-based PII redaction for Zimbabwean data formats (v0.2).

Layer 1 of the redaction pipeline. Known limits: regex cannot detect
names or free-text addresses. NER comes in a later layer.
"""
import re
from dataclasses import dataclass

# Order matters: more specific patterns first.
PATTERNS = {
    # e.g. 63-123456 A 42  /  63-1234567-K-42
    "ZW_NATIONAL_ID": re.compile(
        r"\b\d{2}[-\s]?\d{6,7}[-\s]?[A-Za-z][-\s]?\d{2}\b"
    ),
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
    # +263 77 123 4567 / 0771234567 / 077 123 4567
    "ZW_PHONE": re.compile(
        r"(?<!\d)(?:\+263|00263|0)[\s-]?7[1-9][\s-]?\d{3}[\s-]?\d{4}(?!\d)"
    ),
}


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

    for kind, pattern in PATTERNS.items():
        for m in pattern.finditer(text):
            s, e = m.span()
            if any(s < te and e > ts for ts, te in taken):
                continue  # overlaps an earlier, more specific match
            taken.append((s, e))
            findings.append(Finding(kind, s, e))

    findings.sort(key=lambda f: f.start)
    counters: dict[str, int] = {}
    out, last = [], 0
    for f in findings:
        counters[f.kind] = counters.get(f.kind, 0) + 1
        f.placeholder = f"[{f.kind}_{counters[f.kind]}]"
        f.original = text[f.start:f.end]
        out.append(text[last:f.start])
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