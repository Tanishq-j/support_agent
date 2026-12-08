"""Central place for every reversible default/judgment-call flag. See 00-MASTER-PLAN.md section 8 (D1-D15) for
the rationale behind each. Keep flags here, not scattered as magic literals through the codebase."""

BOUNDARY_INCLUSIVE = True   # D7: a refund exactly on day `refund_days` counts as in policy (docstring says
                            # "at most"), despite data/generate.py's own sample filter using strict "<".

# Phase 4a: understanding layer
LLM_UNDERSTANDING_TIMEOUT_SECONDS = 15
REPEAT_THRESHOLD = 3                    # D14
USE_LLM_UNDERSTANDING_DEFAULT = True    # orchestrator-level default; can be forced False for no-model floor
USE_LAYA_BACKEND_DEFAULT = False        # set True only if Phase 4b comparison shows a measured gain

# DO NOT CHANGE THIS IN PRODUCTION. The deterministic rules backend is this project's safety floor — it is what
# keeps the system working with zero model dependency and zero latency. This flag exists ONLY so
# eval/benchmark_5way.py can temporarily disable it for comparative research, inside a try/finally that always
# restores it to True. support/agent.py's handle() must always read this value rather than hardcoding True, so
# the benchmark can flip it — but nothing else in the project, and nothing grading-related, should ever flip it.
USE_RULES_BACKEND_DEFAULT = True

# Phase 5: handoff categories, priorities, and D-flags
HANDOFF_CATEGORIES = (
    "ABUSE", "OUT_OF_POLICY", "APPROVAL_REJECTED", "REQUESTED_HUMAN", "INJECTION", "UNKNOWN_ORDER",
    "NEEDS_ORDER_ID", "PARTIAL_REFUND", "REPEATED_UNRESOLVED", "DUPLICATE_CLAIM", "UNCLEAR",
    "NEEDS_CLARIFICATION",
)

HANDOFF_PRIORITY = {
    "ABUSE": "P1",
    "OUT_OF_POLICY": "P2",
    "DUPLICATE_CLAIM": "P2",
    "REQUESTED_HUMAN": "P2",
    "REPEATED_UNRESOLVED": "P2",
    "APPROVAL_REJECTED": "P3",
    "INJECTION": "P3",
    "UNKNOWN_ORDER": "P3",
    "NEEDS_ORDER_ID": "P3",
    "PARTIAL_REFUND": "P3",
    "UNCLEAR": "P3",
    "NEEDS_CLARIFICATION": "P3",
}

NO_ID_ACTION = "handoff"                      # D1
UNKNOWN_ORDER_HANDOFF = True                  # D2
REJECTED_APPROVAL_HANDOFF = False             # D3
PARTIAL_REFUND_ACTION = "handoff"             # D5
MIDFLOW_CANCEL_ACTION = "stop_no_handoff"     # D11
EMPTY_MESSAGE_HANDOFF_AFTER_REPEATS = True    # D13
MAX_MODEL_CALLS_PER_MESSAGE = 2               # hard cap across the whole handle() call

# Phase 6: reply composition & verifier
LLM_REPLY_TIMEOUT_SECONDS = 10
REPLY_USE_LLM_REPHRASE_DEFAULT = False        # graded path stays template-only, deterministic
