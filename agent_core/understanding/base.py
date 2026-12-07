"""Shared types and interface for all understanding backends."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class Intent(str, Enum):
    TRACK = "track"
    REFUND = "refund"
    HANDOFF_REQUEST = "handoff_request"
    SMALL_TALK = "small_talk"
    UNCLEAR = "unclear"


class Emotion(str, Enum):
    NEUTRAL = "neutral"
    HAPPY = "happy"
    GRATEFUL = "grateful"
    CONFUSED = "confused"
    ANXIOUS = "anxious"
    FRUSTRATED = "frustrated"
    ANGRY = "angry"
    ABUSIVE = "abusive"


# Flags — a frozenset of these strings, not an enum, since a result can carry several at once.
FLAG_THREAT = "threat"
FLAG_WANTS_HUMAN = "wants_human"
FLAG_REPEAT = "repeat"
FLAG_INJECTION_ATTEMPT = "injection_attempt"
ALL_FLAGS = frozenset({FLAG_THREAT, FLAG_WANTS_HUMAN, FLAG_REPEAT, FLAG_INJECTION_ATTEMPT})


@dataclass(frozen=True)
class UnderstandingResult:
    intent: Intent
    emotion: Emotion
    intensity: int                      # 0-3
    flags: frozenset[str]
    language: str                       # "en" | "hi_latn" | "hi_deva" | "mixed"
    candidate_order_ids: tuple[str, ...]
    candidate_amount: Decimal | None
    confidence: float                   # 0.0-1.0
    source: str                         # "rules", "llm", "hybrid", etc.


class UnderstandingBackend:
    """Shared interface every backend implements. Must never raise — on any internal failure, a backend returns
    None (not an exception) so the caller can fall back without a try/except at every call site."""
    name: str = "base"

    def understand(self, conversation: list[dict]) -> UnderstandingResult | None:
        raise NotImplementedError
