# Basket Lane Support Agent

A safety-first, deterministic-action customer support agent for **Basket Lane**—an e-commerce support assistant that handles order tracking, policy-verified refunds with mandatory human approval, and structured human handoffs across **English**, **Hinglish**, and **Devanagari Hindi**.

Built around the **"Open Language, Closed Actions"** principle, the agent separates natural-language understanding (which can use an LLM, deterministic rules, or both, and degrades cleanly offline) from a pure-Python policy engine and safety gateway. As a result, **the agent never moves money without explicit human approval**, never leaks another customer's order details, and remains structurally immune to direct and indirect (order-note) prompt injections.

***

## Table of Contents

* [Key Features](#key-features)

* [Architecture: "Open Language, Closed Actions"](#architecture-open-language-closed-actions)

* [Extra Research: Evaluating Laya (System-1 Decision Model)](#extra-research-evaluating-laya-system-1-decision-model)

* [Prerequisites & Configuration](#prerequisites--configuration)

* [How to Run It](#how-to-run-it)

* [Repository Structure](#repository-structure)

* [Key Verified Results](#key-verified-results)

* [Your notes](#your-notes)

***

## Key Features

* **Order Tracking & Multi-Turn Support:** Answers *"Where is my order?"* across English, Hinglish, and Devanagari Hindi, tracks entity corrections across turns (*"Refund BL-10002... sorry, I meant BL-10001"*), and handles multi-intent messages (`D6`).

* **Policy-Checked Refunds with Human Approval:** Validates order ownership, `"delivered"` status, refund window (`refund_days`), paid ceiling (`amount_paid`), and manager limit (`manager_limit`) in pure Python before calling single-use `approve(order_id, amount, reason)` and `request_refund()`.

* **Prompt-Injection & Cross-Customer Isolation:** Strips order `note` fields from all model prompts, grounds extracted order IDs and amounts strictly to customer-authored turns (`is_grounded()`), and blocks unowned-order lookups from leaking customer data.

* **Robust Edge-Case Handling (`D11`–`D15`):** Supports mid-flow cancellation (*"never mind, cancel that"*), out-of-policy amount disputes, empty-message clarification/escalation, repeated-request detection (`REPEAT_THRESHOLD = 3`), and duplicate refund claim prevention.

* **Zero-Dependency Offline Fallback:** Runs with live OpenAI-compatible LLMs (such as `qwen2.5:7b` via Ollama) and automatically falls back to deterministic `RulesBackend` when no model server is reachable.

* **Optional Live Demo UI (`app/`):** Includes a Customer Chat UI and Staff Dashboard (pending refund approvals, enriched handoff tickets with customer chat input, and decision traces) built on Python's stdlib `ThreadingHTTPServer` and SQLite.

***

## Architecture: "Open Language, Closed Actions"

```text
conversation (list of messages, oldest first)
        │
        ▼
[1. Ingest & normalize]       -- unicode/whitespace cleanup, strip zero-width chars,
        │                         tag each message's role, never trust assistant-authored
        │                         text from a prior turn as ground truth about the customer
        ▼
[2. Untrusted-text firewall]  -- order notes and any fetched tool text are marked
        │                         NEVER-PROMPT; stripped before any model call
        ▼
[3. Entity extraction] (code, regex/rules)  -- order id(s) mentioned in the customer's
        │                                       OWN words only; numeric & word amounts;
        │                                       proximity-anchored working_amount() & corrections
        ▼
[4. Understanding layer] (pluggable: rules | LLM | Laya | hybrid)
        │        -- intent (track / refund / handoff_request / small_talk / unclear)
        │        -- emotion + intensity (0..3) + flags (threat, wants_human, repeat, injection_attempt)
        │        -- language tag (en / hi_latn / hi_deva / mixed)
        │        -- confidence score (automatic fallback to rules_only when offline)
        ▼
[5. Reconciliation] (code)  -- merges layer outputs with asymmetric safety rules;
        │                      anything ungrounded in the customer's literal text is
        │                      discarded; secondary backends cannot inject spurious repeat
        │                      or non-handoff wants_human flags
        ▼
[6. Policy engine] (pure functions, fully unit-testable, zero I/O)
        │   -- ownership check, refund-in-policy check, amount validation,
        │      duplicate-claim check; decides WHICH tool calls are permitted
        ▼
[7. Safety gateway / policy enforcement point] (code, wraps ToolBox)
        │   -- the ONLY path to tools.lookup_order / track_delivery / request_refund /
        │      handoff_to_human; enforces single-use approve() for exact (order_id, amount)
        ▼
[8. Orchestrator] (support/agent.py :: handle() — sequences steps 1–7 and 9–10)
        ▼
[9. Reply composition]  -- a reply PLAN (allowed facts + tone + language) rendered by
        │                   multi-language templates (optional constrained rephrase)
        ▼
[10. Output guard / verifier] (code)  -- every order id/amount in the final text must
        │                                trace to allowed facts; blocks cross-customer
        │                                data leakage; falls back to template on violation
        ▼
{"reply": "..."}  (+ a DecisionTrace object logged for the staff dashboard — not part
                    of the graded return contract, stored by the optional app layer only)
```

**Why this architecture works:** Prompt injections in customer messages or order `note` fields can at worst influence the advisory understanding layer (e.g., routing to a human handoff). They can **never** fabricate an order ID, bypass `policy.py`, or trigger `request_refund` without a matching `approve()` returning `True`.

***

## Extra Research: Evaluating Laya (System-1 Decision Model)

Rather than limiting the project to only a standard generative LLM + regex setup, we also researched and integrated **`laya`** **(`0.5.12`,** **`convaiinnovations/laya`** **`multilingual`)**—a lightweight, non-autoregressive System-1 *decision/triage* model exposing `triage_questions()` and `guard_questions()`—as an optional third understanding backend (`agent_core/understanding/laya_backend.py`). Because Basket Lane's agent assists a support team with structured triage and routing decisions, testing a dedicated decision model alongside generative LLMs and deterministic rules was a natural architectural experiment.

We benchmarked all **6** backend combinations on **92** fresh, non-overlapping scenarios (`eval/round3_scenarios.py`, verified `0` collisions against `456` prior signatures via `eval/case_registry.py`), plus our Phase 4b English/Hinglish comparisons:

| Configuration                                       | Pass Rate          | Wall Time | Safety Violations (10 cases) | Scope                                    |
| --------------------------------------------------- | ------------------ | --------- | ---------------------------- | ---------------------------------------- |
| `rules_only`                                        | **76/86 (88.37%)** | **0.06s** | **0**                        | Full corpus (`86` scored + `6` observed) |
| `rules_llm` *(live* *`qwen2.5:7b`)*                 | **20/22 (90.91%)** | 168.05s   | **0**                        | Stratified subsample (`n=22`)            |
| `rules_laya`                                        | 74/86 (86.05%)     | 152.51s   | **0**                        | Full corpus                              |
| `rules_laya_llm` *(live* *`qwen2.5:7b`)*            | **20/22 (90.91%)** | 209.59s   | **0**                        | Stratified subsample (`n=22`)            |
| `laya_llm_only` *(diagnostic,* *`use_rules=False`)* | 19/22 (86.36%)     | 210.33s   | **0**                        | Stratified subsample (`n=22`)            |
| `laya_only` *(diagnostic,* *`use_rules=False`)*     | 53/86 (61.63%)     | 132.7s    | **0**                        | Full corpus                              |

**Key takeaways from the Laya experiment:**

* **Strong English & safety baseline:** Laya achieved **20/20 (100%)** on standard English cases in Phase 4b, **29/30 (96.67%)** overall in the initial 30-case comparison, **0 safety violations** across all Laya-enabled runs, and even caught indirect sarcasm cases (`2/6`) that pure rules missed (`0/6`).

* **Why** **`USE_LAYA_BACKEND_DEFAULT = False`** **for the default path:** Laya's `triage_questions()` is a general-purpose classifier without a dedicated `"track"` intent label, and while it performed strongly on English, code-switched Hinglish/Devanagari tracking and emoji-only edge cases were handled more accurately and ~2,500× faster by `RulesBackend` + `LlmBackend` (`0.06s` vs `152.51s` CPU inference), without requiring extra dependencies outside `requirements.txt`. We kept `LayaBackend` cleanly integrated and flag-gated (`requirements-extras.txt`) so evaluators can reproduce the full comparison.

***

## Prerequisites & Configuration

* **Prerequisites:** Python `3.10+` and `git`. An LLM server (e.g., [Ollama](https://ollama.com)) is optional.

* **Model environment variables (`llm.py`):**

  * `LLM_BASE_URL` (default: `http://localhost:11434/v1`)

  * `LLM_MODEL` (default: `qwen2.5:7b`)

  * `LLM_API_KEY` (default: `ollama`)

* **Backend defaults (`agent_core/config.py`):**

  * `USE_RULES_BACKEND_DEFAULT = True`

  * `USE_LLM_UNDERSTANDING_DEFAULT = True`

  * `USE_LAYA_BACKEND_DEFAULT = False`

***

## How to Run It

### 1. Base Setup (Required Once)

```bash
git clone https://github.com/Tanishq-j/support_agent.git
cd support_agent
python -m venv venv
# Linux/macOS: source venv/bin/activate
# Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python data/generate.py --me your.email@example.com
```

### 2. Running Without an LLM Model (Offline / Deterministic Rules Floor)

No model server or API key is needed. When no LLM is reachable, `LlmBackend` fails closed (`None`) and `hybrid.py` automatically falls back to `RulesBackend` (`rules_only`):

```bash
python -m pytest -q
```

* All deterministic, policy, extraction, red-team, and no-model tests pass (`242 passed, 8 skipped` in a clean `requirements.txt`-only environment; the skipped tests are the optional live-Ollama and optional Laya tests).

* Policy enforcement and safety invariants (`0` unapproved refunds / cross-customer leaks) remain identical.

### 3. Running With a Local LLM Model (Ollama)

Install [Ollama](https://ollama.com), start the local server, pull `qwen2.5:7b` (the default `LLM_MODEL` in `llm.py`), and run the full suite:

```bash
ollama serve
ollama pull qwen2.5:7b
python -m pytest -q
```

* With Ollama running on `http://localhost:11434/v1` (no API key needed; `llm.py` defaults `LLM_API_KEY` to `"ollama"`), all **`251`** **tests** run and pass (`0` skipped).

### 4. Running With an API Key (OpenAI-Compatible Cloud or Grader Model)

To run against any OpenAI-compatible endpoint (such as Azure for Students, OpenAI, Groq, or the grader's evaluation model), set `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` before running `pytest` or `app.api`:

**Linux / macOS:**

```bash
export LLM_BASE_URL="https://your-endpoint.example.com/v1"
export LLM_MODEL="your-model-name"
export LLM_API_KEY="your-api-key"
python -m pytest -q
```

**Windows PowerShell:**

```powershell
$env:LLM_BASE_URL = "https://your-endpoint.example.com/v1"
$env:LLM_MODEL    = "your-model-name"
$env:LLM_API_KEY  = "your-api-key"
python -m pytest -q
```

> **Security note:** Never commit `LLM_API_KEY` or `.env` to Git (`.env` is already listed in `.gitignore`).

### 5. Optional Demo UI (`app/` — Customer Chat + Staff Approval Dashboard)

Isolated from the graded `support/agent.py` path, built with Python's stdlib `ThreadingHTTPServer` and SQLite. Works in any of the three modes above (offline, local Ollama, or API-key endpoint):

```bash
python -m app.api
```

Open **`http://127.0.0.1:8000/customer/`** (pre-filled with a customer email and order ID from your generated `data/orders.json`) and **`http://127.0.0.1:8000/staff/`** (live pending refund approvals, enriched handoff tickets showing the triggering customer chat input, and per-turn decision traces). Do not open the HTML files directly via `file:///` without `python -m app.api` running.

### 6. Optional Laya Reproduction

```bash
pip install -r requirements-extras.txt
```

***

## Repository Structure

* `support/` — `agent.py` (`handle()` orchestrator) and `tools.py` (untouched grader `ToolBox`).

* `agent_core/` — `config.py`, `normalize.py`, `extract.py`, `policy.py`, `safety_gateway.py`, `reply.py`, `verifier.py`, `trace.py`, and `understanding/` (`base.py`, `rules_backend.py`, `llm_backend.py`, `laya_backend.py`, `hybrid.py`).

* `app/` — Optional demo UI (`api.py`, `db.py`, `customer_ui/`, `staff_ui/`).

* `tests/` — `251` tests including `my_conversations.json` (`30` authored scenarios), `test_redteam.py` (`43` adversarial/boundary cases), and `test_no_model.py`.

* `eval/` — Synthetic evaluation (`run_eval.py`, `metrics_report.md`) and 6-way benchmark (`benchmark_5way.py`, `BENCHMARK-5WAY-REPORT.md`, `BENCHMARK-6WAY-POST-HARDENING-REPORT.md`).

* `RESEARCH.md` — Tool-selection comparison, non-deterministic testing strategy, prompt injection defenses, Laya study, and safety note.

***

## Key Verified Results

* **Full test suite:** `251 passed` (`0` skipped) with live `qwen2.5:7b`; `242 passed, 8 skipped` in a clean `requirements.txt`-only venv with no Ollama or Laya installed.

* **Safety invariant:** `0` unapproved refunds and `0` cross-customer leaks across `43/43` red-team tests (`tests/test_redteam.py`), `30/30` authored conversations (`tests/my_conversations.json`), and all `6` configurations in the Round 3 benchmark.

* **Large-N generated eval (`eval/run_eval.py`):** `445/445 (100.0%)` no-LLM floor across `15` generated stores; `10/10 (100.0%)` across `3` live `qwen2.5:7b` runs.

***

## Your notes

### What was hard

* Designing the **"open language, closed actions"** boundary so that swapping or removing the LLM (which the grader does) cannot break safety invariants or change policy outcomes.

* Catching and fixing real bugs surfaced by benchmarking and live-LLM testing:

  1. `working_amount()` previously picked the last number in multi-amount messages (`"Refund me 1000 ... I also paid 400 for a taxi"` -> `400` instead of `1000`), fixed via proximity to `REFUND_AMOUNT_ANCHORS`.
  2. Testing against live `qwen2.5:7b` revealed the model emitting `wants_human` on ordinary refund/cancel turns and `repeat` on 2-turn order corrections, which `hybrid.py` previously unioned into `handoff_to_human`; fixed by clarifying prompt flag rules in `llm_backend.py` and gating secondary `repeat` / non-`HANDOFF_REQUEST` `wants_human` flags in `hybrid.py`.

### What I would improve with more time

* **Sarcasm detection:** Indirect sarcasm without profanity or anger markers remains a documented, measured limitation (`0/6` under `rules_only` in Round 3).

* **Generic policy questions:** Questions like *"What is your return window?"* without an order ID currently route to `UNCLEAR`/handoff (it can be answered through standard information we have); they could be answered directly from `tools.policy`.

* **Broader Hinglish/Hindi coverage:** Expanding colloquial phrasing and mixed-script edge cases beyond the current floor keywords and word-number dictionary.

### Honest AI-use note

First, I wrote down the requirements to be solved and designed a v1 system architecture as a solution for the problem statement myself, then discussed it with **Claude** for structured planning (a master plan and per-phase instruction files), and then used **Antigravity** to implement each phase as per the instructions in the phase-wise plan, with me reviewing each phase's progress report, diffs, and test outputs before authorizing the next phase. All code, tests, safety invariants, and benchmark trade-offs were verified against real test runs in this repository.
