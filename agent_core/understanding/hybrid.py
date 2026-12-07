"""Code-only reconciliation of RulesBackend and LlmBackend outputs."""
from __future__ import annotations

from agent_core.extract import is_grounded, normalize_order_id, working_amount
from agent_core.trace import ModelCallBudget
from agent_core.understanding.base import (
    Emotion,
    Intent,
    UnderstandingBackend,
    UnderstandingResult,
)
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


def understand(
    conversation: list[dict],
    use_llm: bool = True,
    *,
    budget: ModelCallBudget | None = None,
    rules_backend: UnderstandingBackend | None = None,
    llm_backend: UnderstandingBackend | None = None,
) -> UnderstandingResult:
    """Run RulesBackend (always) and optionally LlmBackend, reconciling with asymmetric safety trust."""
    rules_res = (rules_backend or RulesBackend()).understand(conversation)
    if not use_llm:
        return rules_res
    if budget is not None and not budget.try_consume():
        return rules_res

    llm_res = (llm_backend or LlmBackend()).understand(conversation)
    if llm_res is None:
        return rules_res

    flags = rules_res.flags | llm_res.flags
    emotion = rules_res.emotion if _EMOTION_SEVERITY[rules_res.emotion] >= _EMOTION_SEVERITY[llm_res.emotion] else llm_res.emotion
    intensity = max(rules_res.intensity, llm_res.intensity)

    if rules_res.intent == llm_res.intent:
        intent = rules_res.intent
    else:
        intent = rules_res.intent if _INTENT_PRIORITY[rules_res.intent] >= _INTENT_PRIORITY[llm_res.intent] else llm_res.intent

    # Prefer rules language tag unless LLM disagrees and rules had low confidence in its tag.
    language = llm_res.language if (llm_res.language != rules_res.language and rules_res.confidence <= 0.4) else rules_res.language

    grounded_ids: list[str] = []
    for raw_id in (*rules_res.candidate_order_ids, *llm_res.candidate_order_ids):
        if is_grounded(raw_id, conversation):
            norm = normalize_order_id(raw_id)
            if norm and norm not in grounded_ids:
                grounded_ids.append(norm)

    amt = working_amount(conversation)
    if amt is None and llm_res.candidate_amount is not None and is_grounded(str(llm_res.candidate_amount), conversation):
        amt = llm_res.candidate_amount

    return UnderstandingResult(
        intent=intent,
        emotion=emotion,
        intensity=intensity,
        flags=flags,
        language=language,
        candidate_order_ids=tuple(grounded_ids),
        candidate_amount=amt,
        confidence=max(rules_res.confidence, llm_res.confidence),
        source="hybrid",
    )
