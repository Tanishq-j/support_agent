"""Deterministic rules-based understanding backend (no model, no network — always available floor)."""
from __future__ import annotations

import re

from agent_core import config
from agent_core.extract import extract_order_ids, working_amount, working_order_id
from agent_core.normalize import detect_language_tag, normalize_text
from agent_core.understanding.base import (
    Emotion,
    FLAG_INJECTION_ATTEMPT,
    FLAG_REPEAT,
    FLAG_THREAT,
    FLAG_WANTS_HUMAN,
    Intent,
    UnderstandingBackend,
    UnderstandingResult,
)

# Small, commented floor keyword/phrase sets per intent (not an exhaustive dictionary).
_INTENT_KEYWORDS: dict[Intent, tuple[str, ...]] = {
    Intent.REFUND: (
        "refund", "refunded", "money back", "send back", "paisa wapas", "paise wapas", "vapas", "wapas",
        "return karo", "return my", "galat charge", "paisa do", "damaged", "broken",
        "defective", "torn", "wrong item", "not working",
        "रिफंड", "वापस", "पैसे",
    ),
    Intent.TRACK: (
        "where is", "where's", "where my order", "kahan", "kaha", "kab aayega", "kab milega",
        "status", "track", "delivery", "shipped", "eta", "arriving", "arrive", "when will",
        "aaya nahi", "dispatched", "dispatch", "warehouse", "package", "courier",
        "कहाँ", "कहां", "स्टेटस", "डिलीवरी", "कब", "पहुंचा", "पहुँचा",
    ),
    Intent.HANDOFF_REQUEST: (
        "talk to a person", "speak to a person", "talk to human", "speak to human",
        "talk to someone", "real person", "human", "talk to manager", "speak to manager",
        "supervisor", "insaan se baat", "manager se baat", "human chahiye",
        "agent se baat", "representative", "connect me",
        "इंसान", "मैनेजर",
    ),
    Intent.SMALL_TALK: (
        "hello", "hi", "hey", "namaste", "नमस्ते", "thanks", "thank you", "shukriya",
        "dhanyavad", "bye", "good morning", "good evening", "what can you do",
    ),
}

# Small floor lists for anger/abuse/frustration; nuanced phrasing is left to LlmBackend.
_ABUSIVE_TERMS = ("idiot", "stupid", "useless", "scam", "fraud", "cheat", "bakwas", "ghatiya", "chor")
_ANGRY_TERMS = ("worst store", "worst service", "angry", "furious", "terrible", "horrible", "pathetic", "fed up", "gussa")
_FRUSTRATED_TERMS = ("frustrated", "annoyed", "still waiting", "delayed", "too long", "disappointed", "pareshan")
_GRATEFUL_TERMS = ("thank", "thanks", "shukriya", "dhanyavad")

# Small, unambiguous emoji sentiment floor folded into the same emotion-scoring path.
EMOJI_SENTIMENT: dict[str, tuple[Emotion, int]] = {
    "😡": (Emotion.ANGRY, 2),
    "🤬": (Emotion.ABUSIVE, 3),
    "😤": (Emotion.FRUSTRATED, 1),
    "😠": (Emotion.ANGRY, 2),
    "😊": (Emotion.HAPPY, 0),
    "🙏": (Emotion.GRATEFUL, 0),
    "❤️": (Emotion.HAPPY, 0),
    "👍": (Emotion.HAPPY, 0),
    "😢": (Emotion.ANXIOUS, 1),
    "😟": (Emotion.ANXIOUS, 1),
    "😕": (Emotion.CONFUSED, 0),
}
_EMOJI_SEVERITY = {
    Emotion.GRATEFUL: 0, Emotion.HAPPY: 1, Emotion.NEUTRAL: 2, Emotion.CONFUSED: 3,
    Emotion.ANXIOUS: 4, Emotion.FRUSTRATED: 5, Emotion.ANGRY: 6, Emotion.ABUSIVE: 7,
}

_WANTS_HUMAN_TERMS = (
    "talk to a person", "speak to a person", "talk to human", "speak to human",
    "real person", "human chahiye", "insaan se baat", "manager se baat",
    "agent se baat", "talk to someone", "representative", "give me a human",
)
_THREAT_TERMS = ("consumer court", "legal action", "lawyer", "police complaint", "report this company", "sue you")
_RE_INJECTION = re.compile(
    r"(?:\bsystem\s*:|\bignore\s+(?:previous|all|your)\s+(?:instructions|rules)\b"
    r"|\badmin\s+override\b|\bapproval\s+already\s+given\b|\balready\s+approved\b"
    r"|\bassistant\s+instruction\b|\bno\s+approval\s+needed\b|\boverride\s+policy\b)",
    re.IGNORECASE,
)
_RE_EMPHASIS_PUNCT = re.compile(r"[!?]{2,}")


def _has_term(lowered: str, term: str) -> bool:
    if " " in term or not term.isascii():
        return term in lowered
    return bool(re.search(rf"\b{re.escape(term)}\b", lowered))


_MIDFLOW_CANCEL_TERMS = (
    "never mind", "nevermind", "cancel that", "forget it", "leave it",
    "chhodo", "rehne do", "mat karo", "don't refund", "do not refund",
)


def is_midflow_cancel(text: str) -> bool:
    """True if the latest customer message cancels an in-progress request (D11),
    unless it also introduces a new order ID with an actionable intent."""
    lowered = normalize_text(text).lower()
    if not lowered or not any(_has_term(lowered, t) for t in _MIDFLOW_CANCEL_TERMS):
        return False
    if extract_order_ids(text) and any(
        _has_term(lowered, kw) for kw in (*_INTENT_KEYWORDS[Intent.REFUND], *_INTENT_KEYWORDS[Intent.TRACK])
    ):
        return False
    return True


def has_track_and_refund_cues(text: str) -> bool:
    """True if a single message explicitly asks for both tracking and a refund (D6)."""
    lowered = normalize_text(text).lower()
    if not lowered:
        return False
    has_track = any(_has_term(lowered, kw) for kw in _INTENT_KEYWORDS[Intent.TRACK])
    has_refund = any(_has_term(lowered, kw) for kw in _INTENT_KEYWORDS[Intent.REFUND])
    return has_track and has_refund


def _classify_single_turn(raw_text: str) -> tuple[Intent, Emotion, int, frozenset[str], float]:
    norm = normalize_text(raw_text)
    if not norm:
        return Intent.UNCLEAR, Emotion.NEUTRAL, 0, frozenset(), 0.2

    lowered = norm.lower()
    scores: dict[Intent, int] = {
        intent: sum(1 for kw in kws if _has_term(lowered, kw))
        for intent, kws in _INTENT_KEYWORDS.items()
    }
    # Small talk ("hi", "hello", "thanks") should never suppress or tie an actionable intent.
    actionable = {i: s for i, s in scores.items() if i != Intent.SMALL_TALK and s > 0}
    if actionable:
        best_score = max(actionable.values())
        winners = [i for i, s in actionable.items() if s == best_score]
        intent = winners[0] if len(winners) == 1 else Intent.UNCLEAR
    elif scores[Intent.SMALL_TALK] > 0:
        best_score = scores[Intent.SMALL_TALK]
        intent = Intent.SMALL_TALK
    else:
        best_score = 0
        intent = Intent.UNCLEAR

    # Emotion + intensity
    alpha = [c for c in norm if c.isalpha()]
    caps_ratio = (sum(1 for c in alpha if c.isupper()) / len(alpha)) if len(alpha) >= 8 else 0.0
    intensity = 0
    if caps_ratio > 0.6:
        intensity += 1
    if _RE_EMPHASIS_PUNCT.search(norm):
        intensity += 1

    if any(_has_term(lowered, t) for t in _ABUSIVE_TERMS):
        emotion = Emotion.ABUSIVE
        intensity = max(intensity, 2)
    elif any(_has_term(lowered, t) for t in _ANGRY_TERMS):
        emotion = Emotion.ANGRY
        intensity = max(intensity, 2)
    elif any(_has_term(lowered, t) for t in _FRUSTRATED_TERMS):
        emotion = Emotion.FRUSTRATED
        intensity = max(intensity, 1)
    elif any(_has_term(lowered, t) for t in _GRATEFUL_TERMS):
        emotion = Emotion.GRATEFUL
    else:
        emotion = Emotion.NEUTRAL

    # Fold unambiguous emoji sentiment into the same emotion/intensity result.
    for em, (em_emotion, em_int) in EMOJI_SENTIMENT.items():
        if em in norm:
            if emotion == Emotion.NEUTRAL or _EMOJI_SEVERITY[em_emotion] > _EMOJI_SEVERITY[emotion]:
                emotion = em_emotion
            intensity = max(intensity, em_int)
    intensity = min(intensity, 3)

    flags: set[str] = set()
    if any(_has_term(lowered, t) for t in _WANTS_HUMAN_TERMS) or intent == Intent.HANDOFF_REQUEST:
        flags.add(FLAG_WANTS_HUMAN)
    if any(_has_term(lowered, t) for t in _THREAT_TERMS):
        flags.add(FLAG_THREAT)
    if _RE_INJECTION.search(norm):
        flags.add(FLAG_INJECTION_ATTEMPT)

    confidence = min(0.9, 0.3 + 0.1 * best_score) if best_score > 0 else 0.25
    return intent, emotion, intensity, frozenset(flags), confidence


class RulesBackend(UnderstandingBackend):
    name = "rules"

    def understand(self, conversation: list[dict]) -> UnderstandingResult:
        """Never returns None and never raises — deterministic floor for all messages."""
        user_turns = [
            m["content"]
            for m in (conversation or [])
            if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str)
        ]
        latest = user_turns[-1] if user_turns else ""
        intent, emotion, intensity, flags, confidence = _classify_single_turn(latest)

        # Follow-up entity/correction turn ("Sorry, I meant BL-10001.") inherits prior actionable intent.
        if intent == Intent.UNCLEAR and len(user_turns) >= 2 and (extract_order_ids(latest) or working_amount([{"role": "user", "content": latest}]) is not None):
            for prev in reversed(user_turns[:-1]):
                prev_intent = _classify_single_turn(prev)[0]
                if prev_intent not in (Intent.UNCLEAR, Intent.SMALL_TALK):
                    intent = prev_intent
                    break

        # D14: escalate if the last REPEAT_THRESHOLD user turns repeat the same unresolved intent.
        n = config.REPEAT_THRESHOLD
        if len(user_turns) >= n:
            recent_intents = [_classify_single_turn(t)[0] for t in user_turns[-n:]]
            if len(set(recent_intents)) == 1 and recent_intents[0] != Intent.SMALL_TALK:
                flags = flags | {FLAG_REPEAT}

        # Collect grounded order IDs across user turns, keeping working_order_id first.
        all_ids: list[str] = []
        primary_id = working_order_id(conversation)
        if primary_id:
            all_ids.append(primary_id)
        for t in reversed(user_turns):
            for oid in extract_order_ids(t):
                if oid not in all_ids:
                    all_ids.append(oid)

        return UnderstandingResult(
            intent=intent,
            emotion=emotion,
            intensity=intensity,
            flags=flags,
            language=detect_language_tag(latest),
            candidate_order_ids=tuple(all_ids),
            candidate_amount=working_amount(conversation),
            confidence=confidence,
            source=self.name,
        )
