"""Show the redacted prompt and the model's raw answer for ONE benchmark prompt.

Counts hide what actually happened. Use this to read the answers behind the numbers:
    python -m evals.peek_model --index 15 --system none
    python -m evals.peek_model --index 15 --mask surrogate
Index is 1-based and matches the [n] numbers printed by evals.bench_model.
"""
import argparse
import sys

import httpx

from evals.bench_model import call_raw
from evals.evaluate import load
from gateway.prompts import SYSTEM_PROMPT
from gateway.redactor import redact
from gateway.surrogates import apply_surrogates, restore, restorable

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, required=True)
    ap.add_argument("--system", choices=["none", "default"], default="none")
    ap.add_argument("--model", default="qwen2.5:0.5b")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--data", default="evals/data/synthetic.jsonl")
    ap.add_argument("--num-predict", type=int, default=120)
    ap.add_argument("--num-ctx", type=int, default=1024)
    ap.add_argument("--mask", choices=["placeholder", "surrogate"], default="placeholder")
    a = ap.parse_args()

    rows = [r for r in load(a.data) if r["group"] == "pii"]
    if not 1 <= a.index <= len(rows):
        sys.exit(f"--index must be between 1 and {len(rows)}")
    text = rows[a.index - 1]["text"]
    clean, findings = redact(text)
    maps = []
    if a.mask == "surrogate":
        clean, maps = apply_surrogates(text, findings, seed=1000 + a.index)
    system = SYSTEM_PROMPT if a.system == "default" else None
    try:
        raw = call_raw(a.url, a.model, clean, 180, a.num_predict, system, a.num_ctx)
        out = raw.get("response", "")
    except httpx.HTTPError as e:
        sys.exit(f"Cannot reach the model at {a.url} ({type(e).__name__}).")
    phs = [f.placeholder for f in findings]
    print(f"SYSTEM PROMPT : {a.system}   MASKING: {a.mask}")
    print(f"MODEL SAW     : {clean}")
    print(f"MODEL ANSWERED: {out!r}")
    print(f"DIAGNOSTICS   : done_reason={raw.get('done_reason')} tokens_generated={raw.get('eval_count')}")
    if a.mask == "surrogate":
        print(f"RESTORED      : {restore(out, maps)!r}")
        print(f"DETAILS       : usable {[m.label for m in maps if restorable(m, out)]} | "
              f"dropped {[m.label for m in maps if not restorable(m, out)]}")
    else:
        print(f"PLACEHOLDERS  : kept {[p for p in phs if p in out]} | dropped {[p for p in phs if p not in out]}")