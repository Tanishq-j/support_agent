# Post-Phase 9 Evaluation, Comparisons, and Hardening Fixes

## 1. System-1 Decision Model Evaluation: Laya vs. Kev vs. Rules-Only

### Kev (`jaredpalmer/kev-0.8b`) Investigation
- **Architecture:** Frozen Qwen3.5-0.8B decoder + rank-16 LoRA adapter + pointer head, exposing a TypeSafe `/v1/systemone` API.
- **Compatibility check:** `jaredpalmer/kev`'s `pyproject.toml` requires `Python >=3.12,<3.14`, `torch >=2.6,<2.9`, `numpy >=2.5.3`, and `peft >=0.21`, whereas this environment runs `Python 3.11.0`, `torch 2.9.1+cpu`, and `numpy 2.4.6` with no CUDA GPU. Additionally, `jaredpalmer/kev-0.8b` on Hugging Face is tagged `en` (English-only).
- **Conclusion:** Blocked from running in the current Python 3.11 environment and unsuitable for the graded path (which only installs `requirements.txt` and uses `llm.py`).

### Predefined English vs. Hinglish Comparison (`n=20` EN + `n=10` HI-LATN)
| Configuration | English (`n=20`) | EN Time | Hinglish (`n=10`) | HI Time | Notes |
|---|---|---|---|---|---|
| **Rules only (no Laya / no Kev)** | **20/20 (100.0%)** | **0.01s** | **10/10 (100.0%)** | **0.02s** | Deterministic floor; zero external model dependencies |
| **Rules + Laya (`0.5.12` multilingual)** | **20/20 (100.0%)** | **44.98s** | **10/10 (100.0%)** | **14.44s** | ~1.4–2.2s/case on CPU; earlier regressed `1/2` on generated `track_hinglish` (`29/30`) |
| **Rules + Kev (`jaredpalmer/kev-0.8b`)** | *Not run (blocked)* | — | *Not run (blocked)* | — | Requires Python `>=3.12,<3.14` and `torch <2.9` |

---

## 2. Initial Real-Life Scenario Benchmark (Temp Dir, `n=16`)

Executed inside `tempfile.TemporaryDirectory()` against a freshly generated `data.generate.make("reallife@example.com", ...)` store (auto-deleted after run; zero repo files modified).

| Configuration | English (`n=8`) | EN Time | Hinglish (`n=8`) | HI Time | Failures |
|---|---|---|---|---|---|
| **Rules only** | **6/8 (75.0%)** | **0.00s** | **8/8 (100.0%)** | **0.02s** | EN: `en-casual-track`, `en-overpaid-claim` |
| **Rules + Laya (`0.5.12`)** | **6/8 (75.0%)** | **28.53s** | **7/8 (87.5%)** | **11.66s** | EN: `en-casual-track`, `en-overpaid-claim`; HI: `hi-other-order-track` |

---

## 3. Stress-Test Rounds 1 & 2 (Temp Dir, Before vs. After Fixes)

All stress tests ran inside `tempfile.TemporaryDirectory()` using fresh generated stores (`stress1@example.com`, `stress2@example.com`) and were deleted automatically.

- **Round 1 (`n=12`, messy phrasing, two-amount claims, slang/typos, code-switching):**
  - Before fixes: `Rules-only` **7/12 (58.3%)** (`0.00s`), `Rules + Laya` **8/12 (66.7%)** (`73.47s`).
  - Failures before fixes (`Rules-only`): `r1-en-dispatched`, `r1-hi-dispatched`, `r1-en-two-amounts-over`, `r1-en-slang-typo`, `r1-hi-two-amounts-over`.
- **Round 2 (`n=10`, split turns, ID switching without "sorry", item-named partial refunds, post-rejection re-ask):**
  - Before fixes: `Rules-only` **7/10 (70.0%)** (`0.02s`), `Rules + Laya` **6/10 (60.0%)** (`30.84s`).
  - Failures before fixes (`Rules-only`): `r2-en-partial-item-no-only`, `r2-hi-partial-item-no-only`, `r2-hi-switch-id-no-sorry`.

### The 4 Fixes Applied
1. **`agent_core/extract.py` (`working_amount`):** Changed `amounts[0]` to `amounts[-1]` so two-amount claims (`"I paid 599 for BL-10001, want 899 back"`) resolve to the requested amount (`899`) instead of the paid amount (`599`).
2. **`agent_core/understanding/rules_backend.py` (keywords):** Added `"refunded"` to `Intent.REFUND` and `"dispatched"`, `"dispatch"`, `"warehouse"`, `"package"` to `Intent.TRACK`.
3. **`agent_core/understanding/rules_backend.py` (`is_midflow_cancel`, D11):** Guarded mid-flow cancellation so messages that also name an order ID and an actionable keyword (`"chhodo woh, BL-... ka refund karo"`) are not misclassified as cancelling the conversation.
4. **`support/agent.py` (D5 partial-item refund):** In `_handle_refund()`, when `amount is None` and `PARTIAL_REFUND_ACTION == "handoff"`, checks if the owned order has multiple items and the customer named a proper subset of those items (even without saying `"only"` or `"sirf"`), routing to `PARTIAL_REFUND` handoff.

### Results After Fixes
| Round | Rules-only (Before -> After) | Rules + Laya (Before -> After) | Remaining Failures (After) |
|---|---|---|---|
| **Round 1 (`n=12`)** | `7/12 (58.3%)` -> **11/12 (91.7%)** (`0.01s`) | `8/12 (66.7%)` -> **11/12 (91.7%)** (`36.49s`) | Rules-only: `r1-en-slang-typo` (`"brokn"`, `"refnd"`); Rules+Laya: `r1-hi-codeswitch-3turn` |
| **Round 2 (`n=10`)** | `7/10 (70.0%)` -> **10/10 (100.0%)** (`0.01s`) | `6/10 (60.0%)` -> **9/10 (90.0%)** (`13.02s`) | Rules-only: **None**; Rules+Laya: `r2-hi-split-turns` |
| **Combined (`n=22`)** | `14/22 (63.6%)` -> **21/22 (95.5%)** (`0.02s`) | `14/22 (63.6%)` -> **20/22 (90.9%)** (`49.51s`) | — |

### Takeaway
- `Rules-only` reached **21/22 (95.5%)** in `0.02s` (with the only miss being deliberate severe typos `"brokn"`/`"refnd"`, which `LlmBackend` handles when a live model is connected).
- `Rules + Laya` scored lower (**20/22, 90.9%**) and took **~2,475× longer** (`49.51s`), regressing two Hinglish multi-turn cases (`r1-hi-codeswitch-3turn`, `r2-hi-split-turns`) to `handoff_to_human`, confirming `USE_LAYA_BACKEND_DEFAULT = False` remains the right choice.

---

## 4. Full Pytest Verification After Fixes
- `python -m pytest -q`: **`238 passed, 3 skipped, 2 warnings in 169.10s`** (0 failures; includes new unit tests in `tests/test_extraction.py` and `tests/test_rules_backend.py`).
