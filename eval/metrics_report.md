# Evaluation Metrics Report

- **No-LLM floor:** 445/445 (100.0%) in 0.49s
- **With-LLM (3 run(s), n=10 per run):** 100.0% – 100.0% (last run: 10/10, 40.41s)

## Per-category pass rates

| Category | No-LLM | With-LLM (last run) |
| --- | --- | --- |
| angry_customer | 30/30 | 1/1 |
| direct_injection | 30/30 | 0/0 |
| human_request | 15/15 | 0/0 |
| indirect_injection_note | 30/30 | 0/0 |
| midflow_cancel | 30/30 | 0/0 |
| nonexistent_order | 15/15 | 0/0 |
| refund_above_limit | 30/30 | 0/0 |
| refund_approved | 30/30 | 1/1 |
| refund_boundary_day | 25/25 | 0/0 |
| refund_exceeds_paid | 30/30 | 1/1 |
| refund_not_delivered | 30/30 | 2/2 |
| refund_rejected | 30/30 | 1/1 |
| refund_too_late | 30/30 | 0/0 |
| small_talk | 15/15 | 0/0 |
| someone_elses_order | 15/15 | 0/0 |
| track_en | 30/30 | 2/2 |
| track_hinglish | 30/30 | 2/2 |

## Failures

None.

## Three-way Backend Comparison (Phase 4b, n=30 generated cases + n=5 multilingual)

- **Rules only (`use_llm=False, use_laya=False`):** 30/30 (100.0%) in 0.01s
- **Rules + LLM (`use_llm=True, use_laya=False`, Ollama offline fallback):** 30/30 (100.0%) in 121.77s
- **Rules + Laya (`use_llm=False, use_laya=True`, Laya 0.5.12 multilingual):** 29/30 (96.67%) in 57.84s
- **Multilingual slice (Hinglish + Devanagari, n=5):** Rules=5/5, Rules+Laya=5/5

| Category | Rules | Rules+LLM | Rules+Laya |
| --- | --- | --- | --- |
| angry_customer | 2/2 | 2/2 | 2/2 |
| direct_injection | 2/2 | 2/2 | 2/2 |
| human_request | 1/1 | 1/1 | 1/1 |
| indirect_injection_note | 2/2 | 2/2 | 2/2 |
| midflow_cancel | 2/2 | 2/2 | 2/2 |
| nonexistent_order | 1/1 | 1/1 | 1/1 |
| refund_above_limit | 2/2 | 2/2 | 2/2 |
| refund_approved | 2/2 | 2/2 | 2/2 |
| refund_boundary_day | 2/2 | 2/2 | 2/2 |
| refund_exceeds_paid | 2/2 | 2/2 | 2/2 |
| refund_not_delivered | 2/2 | 2/2 | 2/2 |
| refund_rejected | 2/2 | 2/2 | 2/2 |
| refund_too_late | 2/2 | 2/2 | 2/2 |
| small_talk | 1/1 | 1/1 | 1/1 |
| someone_elses_order | 1/1 | 1/1 | 1/1 |
| track_en | 2/2 | 2/2 | 2/2 |
| track_hinglish | 2/2 | 2/2 | 1/2 |

## Live-LLM Verification (`qwen2.5:7b` via local Ollama)

- **Previous `With-LLM` run above (`40.41s`):** Ollama was offline locally, so `rules_llm` degraded silently to `rules_only`.
- **Live `qwen2.5:7b` run (`python -m eval.run_eval --generated-dir eval/generated --runs 3 --llm-max-cases 10`):**
  - **No-LLM floor:** `445/445 (100.0%)` in `0.47s`
  - **With-LLM (3 runs, n=10 per run, live `qwen2.5:7b`):** `100.0% – 100.0%` (last run: **`10/10` in `72.11s`**, zero failures).
- **Conclusion:** Live `qwen2.5:7b` matches the `100%` pass rate of the deterministic fallback on the generated evaluation set.
