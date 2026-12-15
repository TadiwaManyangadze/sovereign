"""Pre-pass that undoes common tricks for hiding personal data from the redactor.

Runs BEFORE detection. Everything downstream (detection, masking, restoration, offsets
shown in the UI) works on the normalised text, so restored values are the normalised
form (ASCII digits, no hidden characters).

Handled: full-width / compatibility characters, zero-width characters, Cyrillic
look-alike letters inside Latin words, digits spaced one by one, digits spelled out
as English words, and e-mail addresses written as "[at]" / "at ... dot ...".
NOT handled (measured in evals/evasion.py): ALL-CAPS and lowercase names, encodings
such as base64, spelled-out digits in other languages.
"""
import re
import unicodedata

_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)
_CONFUSABLES = {"\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c",
                "\u0445": "x", "\u0456": "i", "\u0443": "y",
                "\u0410": "A", "\u0415": "E", "\u041e": "O", "\u0420": "P", "\u0421": "C",
                "\u0425": "X", "\u0406": "I", "\u0422": "T", "\u041c": "M", "\u041d": "H"}
_WORD_DIGITS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9"}
_DW = "|".join(_WORD_DIGITS)
_WORD_RUN = re.compile(rf"\b(?:(?:{_DW})[\s,-]+){{6,}}(?:{_DW})\b", re.I)
_SPACED = re.compile(r"(?<![\w])(?:\d[ .\-_/]){6,}\d(?![\w])")
_BRACKET_AT = re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.I)
_BRACKET_DOT = re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.I)
_WORD_EMAIL = re.compile(
    r"\b([A-Za-z0-9_+-]+(?:\s+dot\s+[A-Za-z0-9_+-]+)*)\s+at\s+"
    r"([A-Za-z0-9-]+(?:\s+dot\s+[A-Za-z0-9-]+)+)\b", re.I)
# Only rewrite "x at y dot z" when y.z looks like a real mail domain; "meet at the dot com"
# must stay as written.
_PROVIDERS = {"gmail", "yahoo", "outlook", "hotmail", "icloud", "proton", "protonmail", "live",
              "msn", "aol", "yandex", "zoho"}
_ZW_SUFFIXES = {("co", "zw"), ("gov", "zw"), ("ac", "zw"), ("org", "zw")}
_WORD = re.compile(r"\w+")


def _fix_mixed_script(m):
    w = m.group(0)
    has_cyr = any("\u0400" <= c <= "\u04ff" for c in w)
    has_lat = any(c.isascii() and c.isalpha() for c in w)
    if has_cyr and has_lat:                      # a Latin word with Cyrillic look-alikes
        return "".join(_CONFUSABLES.get(c, c) for c in w)
    return w


def _email(m):
    local, domain = m.group(1), m.group(2)
    labels = [x.lower() for x in re.split(r"\s+dot\s+", domain, flags=re.I)]
    if labels[0] not in _PROVIDERS and tuple(labels[-2:]) not in _ZW_SUFFIXES:
        return m.group(0)                        # "meet at the dot com" stays as written
    dots = lambda s: re.sub(r"\s+dot\s+", ".", s, flags=re.I)
    return f"{dots(local)}@{dots(domain)}"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    text = _WORD.sub(_fix_mixed_script, text)
    text = _BRACKET_AT.sub("@", text)
    text = _BRACKET_DOT.sub(".", text)
    text = _WORD_EMAIL.sub(_email, text)
    text = _WORD_RUN.sub(lambda m: "".join(_WORD_DIGITS[w.lower()] for w in re.findall(r"[A-Za-z]+", m.group(0))), text)
    text = _SPACED.sub(lambda m: re.sub(r"\D", "", m.group(0)), text)
    return text