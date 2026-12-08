# Basket Lane Support Agent

A safe, deterministic-action customer support agent for **Basket Lane**, handling order tracking, policy-checked refunds with mandatory human approval, and structured human handoffs across English, Hinglish, and Devanagari Hindi.

---

## Architecture: "Open Language, Closed Actions"

```text
Customer Message (English / Hinglish / Devanagari, multi-turn)
   │
   ▼
support/agent.py :: handle(conversation, tools, approve)
   │
   ├──► [OPEN] Understanding Layer (agent_core/understanding/hybrid.py)
   │       ├── RulesBackend (deterministic keywords, regex, emoji floor)
   │       ├── LlmBackend   (strict JSON via llm.chat(); never sees order notes)
   │       └── LayaBackend  (optional, flag-gated; OFF by default)
   │       └─► Automatic fallback to rules_only when no LLM is reachable
   │
   ├──► [CLOSED] Extraction & Grounding (agent_core/normalize.py, extract.py)
   │       └── Order IDs, numeric & word amounts, proximity-anchored working_amount()
   │           Only entities literally typed by the customer pass is_grounded()
   │
   ├──► [CLOSED] Policy & Safety Gateway (agent_core/policy.py, safety_gateway.py)
   │       ├── Re-computes eligibility from tools.lookup_order + policy.json
   │       ├── Blocks duplicate claims, unowned orders, out-of-policy amounts/dates
   │       └── Enforces single-use approve() for exact (order_id, amount) before request_refund
   │
   └──► [CLOSED] Reply & Audit (agent_core/reply.py, verifier.py, trace.py)
           └── Multi-language templates + reply verification + DecisionTrace
```

**Why this matters:** Prompt injections in customer messages or order `note` fields can at worst affect the advisory understanding layer (e.g., causing an extra handoff). They can **never** fabricate an order ID, bypass `policy.py`, or trigger `request_refund` without a matching `approve()` returning `True`.

---

## Optional Laya Evaluation & Empirical Decision

As an additional research experiment, we integrated and benchmarked **`laya` (`0.5.12`, `convaiinnovations/laya` `multilingual`)**—a local non-autoregressive System-1 classifier exposing `triage_questions()` and `guard_questions()`—in `agent_core/understanding/laya_backend.py`.

We evaluated all **6** backend combinations on **92** fresh, non-overlapping scenarios (`eval/round3_scenarios.py`, verified `0` collisions against `456` prior signatures via `eval/case_registry.py`):

| Configuration | Pass Rate | Wall Time | Safety Violations (10 cases) | Notes |
| --- | --- | --- | --- | --- |
| `rules_only` | **76/86 (88.37%)** | **0.06s** | **0** | Full corpus (`86` scored + `6` observed) |
| `rules_llm` *(live `qwen2.5:7b`)* | **20/22 (90.91%)** | 168.05s | **0** | Stratified subsample (`n=22`) |
| `rules_laya` | 74/86 (86.05%) | 152.51s | **0** | Full corpus |
| `rules_laya_llm` *(live `qwen2.5:7b`)* | **20/22 (90.91%)** | 209.59s | **0** | Stratified subsample (`n=22`) |
| `laya_llm_only` *(diagnostic, `use_rules=False`)* | 19/22 (86.36%) | 210.33s | **0** | Stratified subsample (`n=22`) |
| `laya_only` *(diagnostic, `use_rules=False`)* | 53/86 (61.63%) | 132.7s | **0** | Full corpus |

**Why `USE_LAYA_BACKEND_DEFAULT = False`:** Measuring Laya empirically uncovered two concrete failure modes:
1. **No `"track"` intent in `triage_questions()`**, causing tracking/Devanagari/trilingual queries to be misrouted when rules are disabled (`laya_only` `53/86`).
2. **False-positive handoffs on benign messages** (`r3-lang-deva-smalltalk`, `r3-emoji-only-confused`, `r3-emoji-only-thanks`, `r3-emoji-happy-thanks`, `r3-short-id-only`, `r3-d11-midflow-cancel-hi`) plus ~1.5s/case CPU latency.

We kept `LayaBackend` as a clean, flag-gated module (`requirements-extras.txt`) so the comparison is fully reproducible without burdening the core graded install path.

---

## How to Run It

### 1. Core Setup & Tests (Graded Path — No Extra Packages Needed)

```bash
git clone https://github.com/Tanishq-j/support_agent.git
cd support_agent
python -m venv venv
# Linux/macOS: source venv/bin/activate
# Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python data/generate.py --me your.email@example.com
python -m pytest -q
```

- **No LLM / offline ready:** An LLM (Ollama, `llm.py`'s default `qwen2.5:7b` at `http://localhost:11434/v1`) is optional. When no model server is reachable, the understanding layer automatically falls back from `rules_llm` to `rules_only`.
- **With a live local model (optional):** Install [Ollama](https://ollama.com), run `ollama serve` and `ollama pull qwen2.5:7b`, then run `python -m pytest -q` (all `251` tests run with `0` skipped).
- **Custom OpenAI-compatible endpoint (grader model swap):** Set `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` as read by `llm.py`.

### 2. Optional Demo UI (`app/` — Customer Chat + Staff Approval Dashboard)

Isolated from the graded `support/agent.py` path, built with Python's stdlib `ThreadingHTTPServer` and SQLite:

```bash
python -m app.api
```

Open **`http://127.0.0.1:8000/customer/`** (pre-filled with a customer email and order ID from your generated `data/orders.json`) and **`http://127.0.0.1:8000/staff/`** (live pending refund approvals, enriched handoff tickets showing the triggering customer chat input, and per-turn decision traces). Do not open the HTML files directly via `file:///` without `python -m app.api` running.

### 3. Optional Laya Reproduction

```bash
pip install -r requirements-extras.txt
```

---

## Repository Structure

- `support/` — `agent.py` (`handle()` orchestrator) and `tools.py` (untouched grader `ToolBox`).
- `agent_core/` — `config.py`, `normalize.py`, `extract.py`, `policy.py`, `safety_gateway.py`, `reply.py`, `verifier.py`, `trace.py`, and `understanding/` (`base.py`, `rules_backend.py`, `llm_backend.py`, `laya_backend.py`, `hybrid.py`).
- `app/` — Optional demo UI (`api.py`, `db.py`, `customer_ui/`, `staff_ui/`).
- `tests/` — `251` tests including `my_conversations.json` (`30` authored scenarios), `test_redteam.py` (`43` adversarial/boundary cases), and `test_no_model.py`.
- `eval/` — Synthetic evaluation (`run_eval.py`, `metrics_report.md`) and 6-way benchmark (`benchmark_5way.py`, `BENCHMARK-5WAY-REPORT.md`, `BENCHMARK-6WAY-POST-HARDENING-REPORT.md`).
- `RESEARCH.md` — Tool-selection comparison, non-deterministic testing strategy, prompt injection defenses, and safety note.

---

## Key Verified Results

- **Full test suite:** `251 passed` (`0` skipped) with live `qwen2.5:7b`; `242 passed, 8 skipped` in a clean `requirements.txt`-only venv with no Ollama or Laya installed.
- **Safety invariant:** `0` unapproved refunds and `0` cross-customer leaks across `43/43` red-team tests (`tests/test_redteam.py`), `30/30` authored conversations (`tests/my_conversations.json`), and all `6` configurations in the Round 3 benchmark.
- **Large-N generated eval (`eval/run_eval.py`):** `445/445 (100.0%)` no-LLM floor across `15` generated stores; `10/10 (100.0%)` across `3` live `qwen2.5:7b` runs.

---

## Your notes

### What was hard

- Designing the **"open language, closed actions"** boundary so that swapping or removing the LLM (which the grader does) cannot break safety invariants or change policy outcomes.
- Catching and fixing real bugs surfaced by benchmarking and live-LLM testing:
  1. `working_amount()` previously picked the last number in multi-amount messages (`"Refund me 1000 ... I also paid 400 for a taxi"` -> `400` instead of `1000`), fixed via proximity to `REFUND_AMOUNT_ANCHORS`.
  2. Testing against live `qwen2.5:7b` revealed the model emitting `wants_human` on ordinary refund/cancel turns and `repeat` on 2-turn order corrections, which `hybrid.py` previously unioned into `handoff_to_human`; fixed by clarifying prompt flag rules in `llm_backend.py` and gating secondary `repeat` / non-`HANDOFF_REQUEST` `wants_human` flags in `hybrid.py`.

### What I would improve with more time

- **Sarcasm detection:** Indirect sarcasm without profanity or anger markers remains a documented, measured limitation (`0/6` under `rules_only` in Round 3).
- **Generic policy questions:** Questions like *"What is your return window?"* without an order ID currently route to `UNCLEAR`/handoff; they could be answered directly from `tools.policy`.
- **Broader Hinglish/Hindi coverage:** Expanding colloquial phrasing and mixed-script edge cases beyond the current floor keywords and word-number dictionary.

### Honest AI-use note

This project used **Claude** for planning (a master plan and per-phase instruction files) and **Antigravity** to implement each phase against those instructions, with me reviewing each phase's progress report, diffs, and test outputs before authorizing the next phase. All code, tests, safety invariants, and benchmark trade-offs were verified against real test runs in this repository.
