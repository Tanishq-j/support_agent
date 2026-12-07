"""Best-effort in-memory DecisionTrace ring buffer for debugging and Phase 9 dashboard."""
from __future__ import annotations

from dataclasses import dataclass, field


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
_MAX_RECENT = 200


def record(trace: DecisionTrace) -> None:
    """Append to an in-memory ring buffer. Best-effort only — never raises."""
    try:
        _RECENT_TRACES.append(trace)
        if len(_RECENT_TRACES) > _MAX_RECENT:
            del _RECENT_TRACES[: len(_RECENT_TRACES) - _MAX_RECENT]
    except Exception:
        pass
