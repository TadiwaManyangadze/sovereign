"""Score a PII detector against labelled prompts.

Metrics
  precision / recall / F1  per entity kind, exact span match
  leak rate                share of gold entities NOT fully covered by predicted
                           spans (any kind). Partial redaction counts as a leak.
  PERSON seen vs unseen    recall on names that are / are not in the gazetteer,
                           to show how well detection generalises.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from evals import handwritten
from gateway.names import NAMES
from gateway.redactor import redact


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def sovereign_detect(text):
    _, findings = redact(text)
    return [(f.kind, f.start, f.end) for f in findings]


def _covered(s, e, spans):
    need = set(range(s, e))
    for ps, pe in spans:
        need -= set(range(ps, pe))
    return not need


def _seen(name):
    return any(t.strip(".,").lower() in NAMES for t in name.split())


def score(rows, detect=sovereign_detect, kinds=None):
    tp, fp, fn = defaultdict(int), defaultdict(int), defaultdict(int)
    leaks, gold_n = defaultdict(int), defaultdict(int)
    split = {"seen": [0, 0], "unseen": [0, 0]}  # [found, total]
    fp_examples, fp_by_group = [], defaultdict(int)

    for row in rows:
        text = row["text"]
        raw = detect(text)
        pred = {p for p in raw if kinds is None or p[0] in kinds}
        gold = {(e["kind"], e["start"], e["end"]) for e in row["entities"]
                if kinds is None or e["kind"] in kinds}
        covered_spans = [(s, e) for _, s, e in pred]

        for k in pred & gold:
            tp[k[0]] += 1
        for k in pred - gold:
            fp[k[0]] += 1
            fp_by_group[row["group"]] += 1
            if len(fp_examples) < 10:
                fp_examples.append((k[0], text[k[1]:k[2]], row["group"]))
        for k in gold - pred:
            fn[k[0]] += 1
        for kind, s, e in gold:
            gold_n[kind] += 1
            if not _covered(s, e, covered_spans):
                leaks[kind] += 1
            if kind == "PERSON":
                b = "seen" if _seen(text[s:e]) else "unseen"
                split[b][1] += 1
                split[b][0] += (kind, s, e) in pred

    table = {}
    for k in sorted(set(tp) | set(fp) | set(fn)):
        p = tp[k] / (tp[k] + fp[k]) if tp[k] + fp[k] else None
        r = tp[k] / (tp[k] + fn[k]) if tp[k] + fn[k] else None
        f1 = 2 * p * r / (p + r) if p and r else 0.0
        table[k] = dict(tp=tp[k], fp=fp[k], fn=fn[k], precision=p, recall=r, f1=f1,
                        leak=leaks[k] / gold_n[k] if gold_n[k] else None, gold=gold_n[k])
    total = sum(gold_n.values())
    return dict(table=table, leak=sum(leaks.values()) / total if total else 0.0, total=total,
                fp_by_group=dict(fp_by_group), fp_examples=fp_examples, person_split=split)


def _f(x):
    return "n/a" if x is None else f"{x:.3f}"


def render(title, n_prompts, res):
    lines = [f"### {title}", "", "| Entity | Gold | Precision | Recall | F1 | Leak rate |",
             "|---|---|---|---|---|---|"]
    for k, m in res["table"].items():
        lines.append(f"| {k} | {m['gold']} | {_f(m['precision'])} | {_f(m['recall'])} | "
                     f"{m['f1']:.3f} | {_f(m['leak'])} |")
    lines += ["", f"Prompts: {n_prompts} | Gold entities: {res['total']} | "
                  f"**Overall leak rate: {res['leak']:.1%}**"]
    sp = res["person_split"]
    if sp["seen"][1] or sp["unseen"][1]:
        def r(b):
            return f"{b[0]}/{b[1]} ({b[0] / b[1]:.0%})" if b[1] else "n/a"
        lines.append(f"PERSON recall, names in gazetteer: {r(sp['seen'])} | not in gazetteer: {r(sp['unseen'])}")
    if res["fp_by_group"]:
        lines.append(f"False positives by prompt group: {res['fp_by_group']}")
    if res["fp_examples"]:
        lines.append("Example false positives: " + "; ".join(
            f"{k}: '{t}' ({g})" for k, t, g in res["fp_examples"]))
    return "\n".join(lines)


def get_detector(name):
    if name == "sovereign":
        return sovereign_detect, None
    import spacy
    nlp = spacy.load("en_core_web_sm")
    if name == "hybrid":
        def hybrid(text):
            base = sovereign_detect(text)
            extra = [("PERSON", e.start_char, e.end_char) for e in nlp(text).ents
                     if e.label_ == "PERSON"
                     and not any(e.start_char < b[2] and e.end_char > b[1] for b in base)]
            return base + extra
        return hybrid, None
    return (lambda t: [("PERSON", e.start_char, e.end_char) for e in nlp(t).ents
                       if e.label_ == "PERSON"]), {"PERSON"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="evals/data/synthetic.jsonl")
    ap.add_argument("--detector", choices=["sovereign", "spacy", "hybrid"], default="sovereign")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    detect, kinds = get_detector(a.detector)
    parts = []
    for title, rows in [("Synthetic (generated)", load(a.data)),
                        ("Handwritten (different style)", handwritten.load())]:
        parts.append(render(f"{a.detector}: {title}", len(rows), score(rows, detect, kinds)))
    md = "\n\n".join(parts)
    print(md)
    out = a.out or f"evals/results/{a.detector}.md"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(md + "\n", encoding="utf-8")