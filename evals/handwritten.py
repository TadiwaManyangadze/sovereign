"""Hand-written test prompts in a different style from the generator templates.

Markup: {{KIND|text}} marks a gold entity. Titles (Mr, Dr...) are NOT part of the
PERSON span. Prompts with no markup are deliberate negatives, several chosen to
look like names or addresses (ordinary words that are also first names, job titles).

Still written by the project author, so still optimistic. Real clerk prompts
(with consent, redacted by hand) would be the next step up.
"""
import re

SAMPLES = [
    "Dear Mrs {{PERSON|Ndlovu}}, your application for {{ADDRESS|Stand 214, Mkoba}} has been received.",
    "Patient {{PERSON|Gift Mavhunga}} (ID {{ZW_NATIONAL_ID|29-345678 D 29}}) needs a repeat prescription.",
    "Please call Dr. {{PERSON|Tafara Zvobgo}} on {{ZW_PHONE|+263 77 456 7890}} before Friday.",
    "Name: {{PERSON|Precious Dlamini}}; Phone: {{ZW_PHONE|0782 345 678}}; Email: {{EMAIL|precious.d@gmail.com}}",
    "Summarise this complaint from {{PERSON|Lovemore Chuma}} of {{ADDRESS|House No. 88, Mbare 2}}.",
    "Mr {{PERSON|Chenjerai Makuvaza}} has asked about his pension, contact {{ZW_PHONE|0712 987 654}}.",
    "Employee {{PERSON|Rumbidzai Mapfumo}} requested sick leave; her ID is {{ZW_NATIONAL_ID|70-1234567 K 59}}.",
    "Forward the note to {{EMAIL|tafadzwa@council.gov.zw}} and cc {{EMAIL|hr@council.gov.zw}}.",
    "Tenant {{PERSON|Nomsa Sibanda}} lives at {{ADDRESS|23 Fife Street, Hillside}}.",
    "The beneficiary, {{PERSON|Tapiwa Chirwa}}, collected USD 250 on 3 March 2026.",
    "Reminder: {{PERSON|Rudo Ncube}}'s stand fees are overdue.",
    "Summarise: {{PERSON|Sipho}} called from {{ZW_PHONE|+263 73 111 2233}} about a refund.",
    "Applicant {{PERSON|Kudzai Mutasa}} submitted form R12 at {{ADDRESS|45 Samora Machel Street, Glen Norah}}.",
    "Memory usage on the clinic server is high. How do I troubleshoot it?",
    "Blessing of the new borehole will take place on 14 March 2026. Draft a notice.",
    "Privilege escalation is a common attack. Summarise it for a non-technical audience.",
    "Mutare and Gweru both reported flooding; summarise the Civil Protection Unit statement.",
    "Explain the role of the Chief Executive Officer in a Rural District Council.",
    "Dear Sir, please confirm the meeting for Thursday.",
    "What is the Cyber and Data Protection Act and who does it apply to?",
]
_MARK = re.compile(r"\{\{([A-Z_]+)\|(.+?)\}\}")


def parse(marked: str):
    out, ents, last, pos = [], [], 0, 0
    for m in _MARK.finditer(marked):
        chunk = marked[last:m.start()]
        out.append(chunk)
        pos += len(chunk)
        val = m.group(2)
        ents.append({"kind": m.group(1), "start": pos, "end": pos + len(val)})
        out.append(val)
        pos += len(val)
        last = m.end()
    out.append(marked[last:])
    return "".join(out), ents


def load():
    rows = []
    for i, s in enumerate(SAMPLES):
        text, ents = parse(s)
        rows.append({"id": i, "group": "handwritten", "text": text, "entities": ents})
    return rows