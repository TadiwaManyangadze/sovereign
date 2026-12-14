# Sovereign

**An on-premise LLM gateway for Zimbabwean public institutions.**
It removes personal data from prompts before they reach a locally hosted model,
restores it in the answer, and keeps a tamper-evident audit log.

> **Status:** v0.4 prototype. Built and tested on synthetic data only.
> Not safe for real citizen data yet: see [Limitations](#limitations).

## The problem

Councils, clinics and ministries handle citizen data: national IDs, phone numbers,
addresses. Staff already use AI tools to draft letters and summarise records. Each
prompt that contains personal data and goes to a foreign API leaves the country and
may breach Zimbabwe's Cyber and Data Protection Act (2021). Running the model locally
fixes where the data goes, but not what staff type into it.

## What it does

```
Staff member ──▶ SOVEREIGN ──▶ local model (Ollama)
                    │
                    ├─ 1. detect and replace personal data with placeholders
                    ├─ 2. forward only the cleaned prompt
                    ├─ 3. put the real values back into the answer
                    └─ 4. append a hash-chained audit entry (counts only, never content)
```

Prompt: `Write to Tendai Moyo, ID 63-123456 A 42, phone 0771234567`
The model sees: `Write to [PERSON_1], ID [ZW_NATIONAL_ID_1], phone [ZW_PHONE_1]`

Detected: Zimbabwean national IDs, mobile numbers, emails, addresses
(`House No. 4521, Budiriro 5`, `Stand 102, Borrowdale`, `23 Fife Street, Hillside`),
and person names (gazetteer plus context cues such as `Mr`, `Name:`, `patient`).



## Threat model

| Threat | Control | Status |
|---|---|---|
| Staff paste citizen data into prompts | Redaction layer | Partial: see evaluation |
| Insider misuse, no accountability | Hash-chained audit log, `python -m gateway.audit` | Done, see `docs/audit.md` |
| Log becomes a second leak | Log holds counts only; tested | Done |
| Prompt injection | Attack suite and defences | Not started |
| Data sent to a non-local model | Gateway talks to `OLLAMA_URL` | Not enforced: that URL can point anywhere |
| Unauthorised use | API keys | Not started: the gateway has no authentication |

## Evaluation

Two sets: 500 synthetic prompts (873 labelled entities, `evals/generate.py`, seed 42)
and 20 hand-written prompts in a different style (`evals/handwritten.py`).
**Leak rate** is the share of entities not fully covered by redaction. A name that is
only partly hidden counts as a leak.

| Entity | Precision | Recall | Leak rate |
|---|---|---|---|
| Email | 1.000 | 1.000 | 0.0% |
| Address | 1.000 | 1.000 | 0.0% |
| National ID | 0.736 | 1.000 | 0.0% |
| Phone | 1.000 | 0.939 | 6.1% |
| Person | 0.983 | 0.773 | 22.7% |

**Overall leak rate: 49.6% (patterns only) → 9.4% (with names, addresses, flexible phone grouping).**
On the hand-written set: 8.0% (25 entities).

**Read the person row carefully.** Recall on names the gazetteer contains is 99%, but on
names it does not contain it is **39%**. The gazetteer holds 26 names, so real-world
performance will track the 39% figure, not the 99% one.

Reproduce: `python -m evals.generate && python -m evals.evaluate`

## Limitations

- **Unseen names with no cue are missed.** This is the largest known leak.
- **The national ID format is an assumption**, not an official specification. ID-shaped
  reference numbers cannot be told apart from real IDs by pattern, which causes all 52
  ID false positives in the test set.
- **All 12 missed phone numbers** are a deliberate letter-O typo variant.
- **Test data was written by the same author as the detectors**, so results are optimistic.
  The hand-written set has only 25 entities and is not evidence of generalisation.
- **Not yet measured:** how often a small local model keeps placeholders intact (so
  restoration works), and response latency on typical office hardware.
- **No authentication, no HTTPS.** Do not expose it beyond localhost.
- **Audit log:** cannot detect truncation of the newest entries without an external
  anchor; needs a single server worker. Details in `docs/audit.md`.

## Run it

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

$env:BACKEND="echo"                  # no model needed: echoes the redacted prompt
uvicorn gateway.main:app             # open http://localhost:8000
```

With a real model: install [Ollama](https://ollama.com), then
`ollama pull qwen2.5:0.5b`, set `$env:MODEL="qwen2.5:0.5b"`, and start without `BACKEND`.

Tests: `python -m pytest -q`
Verify the audit log: `python -m gateway.audit`

## Roadmap

- [x] Regex redaction for Zimbabwean IDs, phones, emails
- [x] Re-hydration of values in model output
- [x] Name and address detection
- [x] Evaluation harness with leak-rate metric
- [x] Web UI with inspector view
- [x] Hash-chained audit log and verifier
- [ ] Prompt-injection attack suite, with success rates before and after defences
- [ ] Docker Compose and CI
- [ ] Benchmarks: latency and placeholder survival with a real model
- [ ] Optional spaCy name layer (measured: raises unseen-name recall, lowers precision)
- [ ] File upload redaction (PDF, DOCX, CSV)
- [ ] API keys and per-department policy




## Local model behaviour (qwen2.5:0.5b, CPU laptop)

Placeholders only help if the model hands them back, so real values can be restored.
Measured on 20 synthetic prompts (51 placeholders), temperature 0, seed 42:

| | No instruction | With "copy placeholders exactly" instruction |
|---|---|---|
| Placeholders returned | 17/51 (33%) | 0/38 (0%) |
| Degenerate answers (<5 tokens) | 2/20 | 6/16 |
| Failed requests | 0 | 4/20 |

The instruction made this model worse, so it is **off by default** (`USE_SYSTEM_PROMPT=1`
to try it). A 5-prompt preview pointed the other way, which is why the full sample was run.

The gateway cannot rely on the model echoing placeholders, so the response lists the
redacted details the model did not use (`unused_placeholders`) and the UI shows them.

Caveats: single prompts are not reproducible between runs even at temperature 0; the
20 prompts come from about 10 templates, so the effective sample is smaller; some
templates are statements rather than requests, so a refusal is not a placeholder failure.

### Masking comparison (qwen2.5:0.5b, 20 prompts, 51 details)

| Masking | Details returned | Degenerate answers |
|---|---|---|
| Placeholder tokens `[PERSON_1]` (default) | 17/51 (33%) | 2/20 |
| Placeholders + "copy exactly" instruction | 0/38 (0%) | 6/16, 4 failed requests |
| Realistic stand-ins (`MASKING=surrogate`) | 12/51 (24%) | 4/20 |

No approach beat plain placeholders. The stand-in versus placeholder gap is not
significant (p = 0.38), so the limit appears to be the model's capacity, not the token
format. A larger model is the next thing to test.

This measures how often the model repeats a detail, not whether the answer is good: a
reply to a leave request can reasonably omit an ID. The gateway therefore reports
unused details as a warning. In surrogate mode the model never sees the real value, and
the gateway restores it in the answer (example: a stand-in phone number in the model's
reply is swapped back to the real one).

## License

MIT
