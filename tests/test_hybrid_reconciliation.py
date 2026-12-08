"""Pure unit tests for agent_core/understanding/hybrid.py reconciliation logic."""
from decimal import Decimal

from agent_core.understanding.base import (
    Emotion,
    FLAG_INJECTION_ATTEMPT,
    Intent,
    UnderstandingBackend,
    UnderstandingResult,
)
from agent_core.understanding.hybrid import understand


class _StubBackend(UnderstandingBackend):
    def __init__(self, result: UnderstandingResult | None):
        self._result = result

    def understand(self, conversation: list[dict]) -> UnderstandingResult | None:
        return self._result


def _make_res(
    *,
    intent: Intent = Intent.TRACK,
    emotion: Emotion = Emotion.NEUTRAL,
    intensity: int = 0,
    flags: frozenset[str] = frozenset(),
    language: str = "en",
    order_ids: tuple[str, ...] = (),
    amount: Decimal | None = None,
    confidence: float = 0.8,
    source: str = "stub",
) -> UnderstandingResult:
    return UnderstandingResult(
        intent=intent,
        emotion=emotion,
        intensity=intensity,
        flags=flags,
        language=language,
        candidate_order_ids=order_ids,
        candidate_amount=amount,
        confidence=confidence,
        source=source,
    )


def test_hybrid_flag_union_and_emotion_severity():
    convo = [{"role": "user", "content": "Where is BL-10001?"}]
    rules = _StubBackend(_make_res(emotion=Emotion.NEUTRAL, flags=frozenset(), source="rules"))
    llm_stub = _StubBackend(_make_res(emotion=Emotion.ANGRY, intensity=3, flags=frozenset({FLAG_INJECTION_ATTEMPT}), source="llm"))
    merged = understand(convo, use_llm=True, rules_backend=rules, llm_backend=llm_stub)
    assert FLAG_INJECTION_ATTEMPT in merged.flags
    assert merged.emotion == Emotion.ANGRY
    assert merged.intensity == 3
    assert merged.source == "hybrid"

    # Vice versa: rules ANGRY beats llm NEUTRAL
    rules_angry = _StubBackend(_make_res(emotion=Emotion.ANGRY, intensity=2, source="rules"))
    llm_calm = _StubBackend(_make_res(emotion=Emotion.NEUTRAL, intensity=0, source="llm"))
    merged2 = understand(convo, use_llm=True, rules_backend=rules_angry, llm_backend=llm_calm)
    assert merged2.emotion == Emotion.ANGRY


def test_hybrid_intent_disagreement_priority():
    convo = [{"role": "user", "content": "hi"}]
    r1 = _StubBackend(_make_res(intent=Intent.SMALL_TALK, source="rules"))
    l1 = _StubBackend(_make_res(intent=Intent.HANDOFF_REQUEST, source="llm"))
    assert understand(convo, rules_backend=r1, llm_backend=l1).intent == Intent.HANDOFF_REQUEST

    r2 = _StubBackend(_make_res(intent=Intent.UNCLEAR, source="rules"))
    l2 = _StubBackend(_make_res(intent=Intent.REFUND, source="llm"))
    assert understand(convo, rules_backend=r2, llm_backend=l2).intent == Intent.REFUND


def test_hybrid_drops_ungrounded_llm_order_id():
    convo = [{"role": "user", "content": "Check BL-10001 please."}]
    rules = _StubBackend(_make_res(order_ids=("BL-10001",), source="rules"))
    llm_stub = _StubBackend(_make_res(order_ids=("BL-10001", "BL-99999"), source="llm"))
    merged = understand(convo, rules_backend=rules, llm_backend=llm_stub)
    assert merged.candidate_order_ids == ("BL-10001",)


def test_hybrid_falls_back_to_rules_when_disabled_or_none():
    convo = [{"role": "user", "content": "Where is BL-10001?"}]
    res_disabled = understand(convo, use_llm=False)
    assert res_disabled.source == "rules"

    rules = _StubBackend(_make_res(intent=Intent.TRACK, source="rules"))
    llm_none = _StubBackend(None)
    res_none = understand(convo, use_llm=True, rules_backend=rules, llm_backend=llm_none)
    assert res_none.source == "rules"
    assert res_none.intent == Intent.TRACK


def test_hybrid_ignores_spurious_secondary_repeat_and_non_handoff_wants_human():
    convo = [{"role": "user", "content": "Refund BL-10001 please."}]
    rules = _StubBackend(_make_res(intent=Intent.REFUND, source="rules"))
    llm_spurious = _StubBackend(
        _make_res(intent=Intent.REFUND, flags=frozenset({"repeat", "wants_human"}), source="llm")
    )
    merged = understand(convo, use_llm=True, rules_backend=rules, llm_backend=llm_spurious)
    assert "repeat" not in merged.flags
    assert "wants_human" not in merged.flags

    llm_handoff = _StubBackend(
        _make_res(intent=Intent.HANDOFF_REQUEST, flags=frozenset({"wants_human"}), source="llm")
    )
    merged_handoff = understand(convo, use_llm=True, rules_backend=rules, llm_backend=llm_handoff)
    assert "wants_human" in merged_handoff.flags
