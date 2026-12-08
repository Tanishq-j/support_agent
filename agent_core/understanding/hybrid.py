"""Code-only reconciliation of RulesBackend, LlmBackend, and optional LayaBackend outputs."""
from __future__ import annotations

from agent_core.extract import is_grounded, normalize_order_id, working_amount
from agent_core.trace import ModelCallBudget
from agent_core.understanding.base import (
    Emotion,
    FLAG_REPEAT,
    FLAG_WANTS_HUMAN,
    Intent,
    UnderstandingBackend,
    UnderstandingResult,
)
from agent_core.understanding.laya_backend import LayaBackend
from agent_core.understanding.llm_backend import LlmBackend
from agent_core.understanding.rules_backend import RulesBackend

_EMOTION_SEVERITY: dict[Emotion, int] = {
    Emotion.GRATEFUL: 0,
    Emotion.HAPPY: 1,
    Emotion.NEUTRAL: 2,
    Emotion.CONFUSED: 3,
    Emotion.ANXIOUS: 4,
    Emotion.FRUSTRATED: 5,
    Emotion.ANGRY: 6,
    Emotion.ABUSIVE: 7,
}

_INTENT_PRIORITY: dict[Intent, int] = {
    Intent.SMALL_TALK: 0,
    Intent.UNCLEAR: 1,
    Intent.TRACK: 2,
    Intent.REFUND: 3,
    Intent.HANDOFF_REQUEST: 4,
}


def _merge_two(primary: UnderstandingResult, secondary: UnderstandingResult, conversation: list[dict]) -> UnderstandingResult:
    # D14 repeat is a deterministic turn-count rule; ignore secondary wants_human unless its intent is HANDOFF_REQUEST.
    sec_flags = secondary.flags
    if primary.source == "rules":
        sec_flags = sec_flags - {FLAG_REPEAT}
        if secondary.intent != Intent.HANDOFF_REQUEST:
            sec_flags = sec_flags - {FLAG_WANTS_HUMAN}
    flags = primary.flags | sec_flags
    emotion = primary.emotion if _EMOTION_SEVERITY[primary.emotion] >= _EMOTION_SEVERITY[secondary.emotion] else secondary.emotion
    intensity = max(primary.intensity, secondary.intensity)
    intent = (
        primary.intent
        if primary.intent == secondary.intent or _INTENT_PRIORITY[primary.intent] >= _INTENT_PRIORITY[secondary.intent]
        else secondary.intent
    )
    language = secondary.language if (secondary.language != primary.language and primary.confidence <= 0.4) else primary.language

    grounded_ids: list[str] = []
    for raw_id in (*primary.candidate_order_ids, *secondary.candidate_order_ids):
        if is_grounded(raw_id, conversation):
            norm = normalize_order_id(raw_id)
            if norm and norm not in grounded_ids:
                grounded_ids.append(norm)

    amt = working_amount(conversation)
    if amt is None and secondary.candidate_amount is not None and is_grounded(str(secondary.candidate_amount), conversation):
        amt = secondary.candidate_amount

    return UnderstandingResult(
        intent=intent,
        emotion=emotion,
        intensity=intensity,
        flags=flags,
        language=language,
        candidate_order_ids=tuple(grounded_ids),
        candidate_amount=amt,
        confidence=max(primary.confidence, secondary.confidence),
        source="hybrid",
    )


def understand(
    conversation: list[dict],
    use_llm: bool = True,
    use_laya: bool = False,
    budget: ModelCallBudget | None = None,
    rules_backend: UnderstandingBackend | None = None,
    llm_backend: UnderstandingBackend | None = None,
    laya_backend: UnderstandingBackend | None = None,
    use_rules: bool = True,
) -> UnderstandingResult:
    """Run enabled backends (Rules, LLM, Laya) and reconcile with asymmetric safety trust.

    Note: support/agent.py gets order_id/amount directly from agent_core.extract.working_order_id and
    working_amount regardless of use_rules — disabling rules only affects handoff/routing, never safety.
    """
    merged: UnderstandingResult | None = (rules_backend or RulesBackend()).understand(conversation) if use_rules else None

    if use_llm and (budget is None or budget.try_consume()):
        llm_res = (llm_backend or LlmBackend()).understand(conversation)
        if llm_res is not None:
            merged = llm_res if merged is None else _merge_two(merged, llm_res, conversation)

    if use_laya:
        laya_res = (laya_backend or LayaBackend()).understand(conversation)
        if laya_res is not None:
            merged = laya_res if merged is None else _merge_two(merged, laya_res, conversation)

    if merged is None:
        return UnderstandingResult(
            intent=Intent.UNCLEAR,
            emotion=Emotion.NEUTRAL,
            intensity=0,
            flags=frozenset(),
            language="en",
            candidate_order_ids=(),
            candidate_amount=None,
            confidence=0.0,
            source="none",
        )
    return merged
