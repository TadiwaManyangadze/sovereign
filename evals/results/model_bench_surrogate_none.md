### Model benchmark: qwen2.5:0.5b

Machine: Windows-10-10.0.26300-SP0 | prompts requested: 20, answered: 20, errors: 0 | temperature 0, seed 42, max 120 tokens | system prompt: none | masking: surrogate

| Metric | Value |
|---|---|
| Degenerate answers (under 5 tokens) | 4/20 (20%) |
| Stand-ins returned verbatim, all answers | 12/51 (24%) |
| Stand-ins returned verbatim, excluding degenerate answers | 12/40 (30%) |
| Details restorable (full stand-in or a name part) | 12/51 (24%) |
| Placeholders altered (case or format changed) | 0/51 (0%) |
| Prompts where every placeholder survived | 3/20 (15%) |
| Latency median / p95 | 3.5s / 7.7s |
