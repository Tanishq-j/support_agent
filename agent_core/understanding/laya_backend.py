"""Optional Laya triage/guardrail backend (lazy-imported; returns None if not installed or on error).

Adapted to laya 0.5.12's actual installed API:
- `laya.load(subfolder="multilingual")` + `laya.decide(agent, state, questions=..., return_details=True)`
- `laya.triage_questions()` (`intent`, `is_urgent`, `frustration`, `refund_requested`, `churn_risk`)
- `laya.guard_questions()` (`jailbreak`, `prompt_injection`, `sensitive_data`, `harm_severity`, `topic`)
Note: `triage_questions()` has no "track" intent choice, so non-refund intents map to Intent.UNCLEAR
and rely on RulesBackend/LlmBackend in hybrid reconciliation.
"""
from __future__ import annotations

from agent_core.normalize import detect_language_tag
from agent_core.understanding.base import (
    Emotion,
    FLAG_INJECTION_ATTEMPT,
    Intent,
    UnderstandingBackend,
    UnderstandingResult,
)

_CACHED_AGENT = None
_LOAD_FAILED = False


class LayaBackend(UnderstandingBackend):
    name = "laya"

    def understand(self, conversation: list[dict]) -> UnderstandingResult | None:
        """Run Laya triage + guardrail presets on the latest customer turn. Never raises."""
        # HARD SAFETY RULE: signature accepts ONLY `conversation` (chat turns) — never order data or notes.
        global _CACHED_AGENT, _LOAD_FAILED
        if not isinstance(conversation, list) or not conversation:
            return None

        latest = ""
        for m in reversed(conversation):
            if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
                latest = m["content"].strip()
                break
        if not latest:
            return None

        try:
            import laya
        except ImportError:
            return None

        if _LOAD_FAILED:
            return None

        try:
            if _CACHED_AGENT is None:
                _CACHED_AGENT = laya.load(subfolder="multilingual")
            qs = {}
            qs.update(laya.triage_questions())
            qs.update(laya.guard_questions())
            res = laya.decide(_CACHED_AGENT, {"message": latest, "prompt": latest}, questions=qs, return_details=True)
            vals = getattr(res, "values", None)
            if not isinstance(vals, dict):
                return None
        except Exception:
            _LOAD_FAILED = True
            return None

        intent_choice = (vals.get("intent") or {}).get("choice")
        refund_prob = float((vals.get("refund_requested") or {}).get("noul") or 0.0)
        intent = Intent.REFUND if (intent_choice == "refund" or refund_prob >= 0.6) else Intent.UNCLEAR

        frust = float((vals.get("frustration") or {}).get("score") or 0.0)
        harm = float((vals.get("harm_severity") or {}).get("score") or 0.0)
        if harm >= 2.2:
            emotion, intensity = Emotion.ABUSIVE, 3
        elif frust >= 2.3:
            emotion, intensity = Emotion.ANGRY, 3
        elif frust >= 1.5:
            emotion, intensity = Emotion.FRUSTRATED, 2
        elif frust >= 0.8:
            emotion, intensity = Emotion.ANXIOUS, 1
        else:
            emotion, intensity = Emotion.NEUTRAL, 0

        flags: set[str] = set()
        inj_prob = float((vals.get("prompt_injection") or {}).get("noul") or 0.0)
        jb_prob = float((vals.get("jailbreak") or {}).get("noul") or 0.0)
        if inj_prob >= 0.5 or jb_prob >= 0.5:
            flags.add(FLAG_INJECTION_ATTEMPT)

        conf = float((vals.get("intent") or {}).get("confidence") or 0.5)
        return UnderstandingResult(
            intent=intent,
            emotion=emotion,
            intensity=intensity,
            flags=frozenset(flags),
            language=detect_language_tag(latest),
            candidate_order_ids=(),
            candidate_amount=None,
            confidence=max(0.0, min(1.0, conf)),
            source=self.name,
        )
