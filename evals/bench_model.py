"""Measure what a real local model does with redacted prompts.

Question answered: when the model only ever sees placeholders like [ZW_PHONE_1],
how often does it hand them back unchanged, so that restoration works? Also records
latency. Needs a running Ollama, so it is NOT part of the test suite or CI.

Results depend on hardware and model. Settings are fixed (temperature 0, seed 42,
max 120 new tokens) so a rerun on the same machine is comparable. The token cap can
cut long answers short, which slightly understates survival for placeholders that
would have appeared late. Small sample sizes make p95 rough.
"""
import argparse
import platform
import statistics
import sys
import time
from pathlib import Path

import httpx

from evals.evaluate import load
from gateway.prompts import SYSTEM_PROMPT
from gateway.redactor import redact
from gateway.surrogates import apply_surrogates, restorable


def call_raw(url, model, prompt, timeout, num_predict, system=None, num_ctx=1024):
    """Full Ollama JSON reply (includes done_reason and eval_count for diagnosis)."""
    body = {"model": model, "prompt": prompt, "stream": False,
            "options": {"temperature": 0, "seed": 42, "num_predict": num_predict, "num_ctx": num_ctx}}
    if system:
        body["system"] = system
    r = httpx.post(f"{url}/api/generate", timeout=timeout, json=body)
    r.raise_for_status()
    return r.json()


def call(url, model, prompt, timeout, num_predict, system=None, num_ctx=1024):
    return call_raw(url, model, prompt, timeout, num_predict, system, num_ctx).get("response", "")


def run(url, model, rows, timeout, num_predict, system=None, num_ctx=1024, mask="placeholder"):
    lat, errors, skipped = [], 0, 0
    total = survived = altered = prompts_ok = prompts_n = 0
    degenerate = total_ok = survived_ok = prompts_okans = 0   # "ok" = answers of 5+ tokens
    usable_n = 0   # details that can be restored (surrogate mode: full stand-in or a name part)
    for i, row in enumerate(rows, 1):
        clean, findings = redact(row["text"])
        phs = [f.placeholder for f in findings]
        if not phs:
            skipped += 1
            continue
        prompt, maps = clean, []
        if mask == "surrogate":
            prompt, maps = apply_surrogates(row["text"], findings, seed=1000 + i)
        t0 = time.perf_counter()
        try:
            raw = call_raw(url, model, prompt, timeout, num_predict, system, num_ctx)
        except httpx.HTTPError as e:
            errors += 1
            print(f"  [{i}] error: {type(e).__name__}", flush=True)
            continue
        lat.append(time.perf_counter() - t0)
        out = raw.get("response", "")
        ntok = raw.get("eval_count")
        is_degenerate = (ntok < 5) if isinstance(ntok, int) else len(out.strip()) < 15
        if mask == "surrogate":
            exact = [m.surrogate in out for m in maps]
            usable = [restorable(m, out) for m in maps]
            near = [False] * len(maps)
        else:
            exact = [p in out for p in phs]
            usable = exact
            near = [(not ex) and (p.lower() in out.lower()) for p, ex in zip(phs, exact)]
        usable_n += sum(usable)
        total += len(phs)
        survived += sum(exact)
        if is_degenerate:
            degenerate += 1
        else:
            prompts_okans += 1
            total_ok += len(phs)
            survived_ok += sum(exact)
        altered += sum(near)
        prompts_n += 1
        prompts_ok += all(usable)
        note = f"  (DEGENERATE: {ntok} tokens)" if is_degenerate else ""
        print(f"  [{i}] {sum(usable)}/{len(phs)} usable, {lat[-1]:.1f}s{note}", flush=True)
    return dict(lat=lat, errors=errors, skipped=skipped, total=total, survived=survived,
                altered=altered, prompts_n=prompts_n, prompts_ok=prompts_ok, degenerate=degenerate,
                total_ok=total_ok, survived_ok=survived_ok, prompts_okans=prompts_okans,
                usable=usable_n)


def render(model, n_req, res, num_predict, system_label="none", mask="placeholder"):
    lat = sorted(res["lat"])
    p = lambda a, b: f"{a}/{b} ({a / b:.0%})" if b else "n/a"
    med = f"{statistics.median(lat):.1f}s" if lat else "n/a"
    p95 = f"{lat[int(0.95 * (len(lat) - 1))]:.1f}s" if lat else "n/a"
    unit = "Stand-ins" if mask == "surrogate" else "Placeholders"
    extra = ([f"| Details restorable (full stand-in or a name part) | {p(res['usable'], res['total'])} |"]
             if mask == "surrogate" else [])
    return "\n".join([
        f"### Model benchmark: {model}", "",
        f"Machine: {platform.platform()} | prompts requested: {n_req}, answered: {res['prompts_n']}, "
        f"errors: {res['errors']} | temperature 0, seed 42, max {num_predict} tokens | "
        f"system prompt: {system_label} | masking: {mask}", "",
        "| Metric | Value |", "|---|---|",
        f"| Degenerate answers (under 5 tokens) | {p(res['degenerate'], res['prompts_n'])} |",
        f"| {unit} returned verbatim, all answers | {p(res['survived'], res['total'])} |",
        f"| {unit} returned verbatim, excluding degenerate answers | {p(res['survived_ok'], res['total_ok'])} |",
        *extra,
        f"| Placeholders altered (case or format changed) | {p(res['altered'], res['total'])} |",
        f"| Prompts where every placeholder survived | {p(res['prompts_ok'], res['prompts_n'])} |",
        f"| Latency median / p95 | {med} / {p95} |", ""])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--model", default="qwen2.5:0.5b")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--data", default="evals/data/synthetic.jsonl")
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--num-predict", type=int, default=120)
    ap.add_argument("--num-ctx", type=int, default=1024)
    ap.add_argument("--system", choices=["none", "default"], default="none",
                    help="'default' sends gateway.prompts.SYSTEM_PROMPT (the placeholder-keeping instruction)")
    ap.add_argument("--mask", choices=["placeholder", "surrogate"], default="placeholder",
                    help="how personal data is hidden: [PERSON_1] tokens or realistic stand-ins")
    a = ap.parse_args()

    rows = [r for r in load(a.data) if r["group"] == "pii"][:a.n]
    print(f"Warming up {a.model} (first call loads it into memory)...", flush=True)
    try:
        call(a.url, a.model, "Say hello.", a.timeout, 8, None, a.num_ctx)
    except httpx.HTTPError as e:
        sys.exit(f"Cannot reach the model at {a.url} ({type(e).__name__}). Is Ollama running and the model pulled?")
    system = SYSTEM_PROMPT if a.system == "default" else None
    res = run(a.url, a.model, rows, a.timeout, a.num_predict, system, a.num_ctx, a.mask)
    md = render(a.model, len(rows), res, a.num_predict, a.system, a.mask)
    print("\n" + md)
    prefix = "surrogate_" if a.mask == "surrogate" else ""
    slug = "" if a.model == "qwen2.5:0.5b" else a.model.replace(":", "-").replace("/", "-") + "_"
    out = Path(f"evals/results/model_bench_{slug}{prefix}{a.system}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")