"""Best-effort in-memory DecisionTrace ring buffer and shared ModelCallBudget."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ModelCallBudget:
    """Shared, mutable, per-handle()-call budget enforcing MAX_MODEL_CALLS_PER_MESSAGE."""
    remaining: int = 2

    def try_consume(self) -> bool:
        """True and decrements if a call is still allowed; False (no decrement) if exhausted."""
        if self.remaining > 0:
            self.remaining -= 1
            return True
        return False


@dataclass
class DecisionTrace:
    """A structured record of what happened for ONE handle() call. Never required for handle() to work."""
    understanding_source: str = ""
    intent: str = ""
    emotion: str = ""
    flags: tuple = ()
    working_order_id: str | None = None
    working_amount: str | None = None
    policy_reason: str | None = None
    tool_calls: list = field(default_factory=list)
    handoff_category: str | None = None
    handoff_priority: str | None = None
    final_reply: str = ""


_RECENT_TRACES: list[DecisionTrace] = []
_VERIFIER_REJECTIONS: list[tuple[str, str]] = []
_MAX_RECENT = 200


def record(trace: DecisionTrace) -> None:
    """Append to an in-memory ring buffer. Best-effort only — never raises."""
    try:
        _RECENT_TRACES.append(trace)
        if len(_RECENT_TRACES) > _MAX_RECENT:
            del _RECENT_TRACES[: len(_RECENT_TRACES) - _MAX_RECENT]
    except Exception:
        pass


def record_verifier_rejection(template_key: str, model_text: str) -> None:
    """Best-effort log of a model-rephrased reply rejected by verifier.py."""
    try:
        _VERIFIER_REJECTIONS.append((template_key, model_text))
        if len(_VERIFIER_REJECTIONS) > _MAX_RECENT:
            del _VERIFIER_REJECTIONS[: len(_VERIFIER_REJECTIONS) - _MAX_RECENT]
    except Exception:
        pass
