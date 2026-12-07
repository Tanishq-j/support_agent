"""Reply composition with multi-language templates, optional LLM rephrase, and verifier guard."""
from __future__ import annotations

from dataclasses import dataclass

import llm
from agent_core import config
from agent_core import trace as trace_mod
from agent_core.trace import ModelCallBudget
from agent_core.verifier import verify_reply


@dataclass(frozen=True)
class ReplyPlan:
    """What the reply is allowed to say."""
    template_key: str
    facts: dict
    language: str = "en"


TEMPLATES: dict[str, dict[str, str]] = {
    "track_status": {
        "en": "Your order status is: {status}.",
        "hi_latn": "Aapke order ka status hai: {status}.",
    },
    "refund_done": {
        "en": "Your refund of {amount} for order {order_id} has been processed (refund ID: {refund_id}).",
        "hi_latn": "Order {order_id} ke liye {amount} ka refund process ho gaya hai (refund ID: {refund_id}).",
    },
    "refund_rejected": {
        "en": "Your refund request for order {order_id} was not approved, so no refund has been issued.",
        "hi_latn": "Order {order_id} ke liye aapka refund request approve nahi hua, isliye koi refund nahi diya gaya hai.",
    },
    "refund_ineligible_handoff": {
        "en": "We're unable to process this refund automatically, so a team member will review and follow up with you.",
        "hi_latn": "Hum yeh refund automatically process nahi kar sakte, hamari team ka ek member ise check karke aapse sampark karega.",
    },
    "not_found_or_not_owned": {
        "en": "I couldn't find an order matching {order_id} under your account. A team member will follow up to help.",
        "hi_latn": "Aapke account mein {order_id} order nahi mila. Hamari team ka ek member madad ke liye aapse sampark karega.",
    },
    "handoff_generic": {
        "en": "I've passed your request to a support team member, and someone will follow up with you shortly.",
        "hi_latn": "Maine aapki request support team ko bhej di hai, jald hi koi aapse sampark karega.",
    },
    "small_talk": {
        "en": "Hello! I can help you track a Basket Lane order or check on a refund. How can I help today?",
        "hi_latn": "Namaste! Main aapka Basket Lane order track karne ya refund check karne mein madad kar sakta hoon. Bataiye kya madad karoon?",
    },
    "unclear_clarify": {
        "en": "Could you please share your order ID (for example, BL-10001) and let me know if you'd like to track it or request a refund?",
        "hi_latn": "Kripya apna order ID (jaise BL-10001) batayein aur batayein ki aapko order track karna hai ya refund chahiye?",
    },
    "midflow_cancelled": {
        "en": "No problem—I have cancelled that request and no refund has been processed. Let me know if you need anything else.",
        "hi_latn": "Koi baat nahi—maine yeh request rok di hai aur koi refund process nahi kiya gaya hai. Aur koi madad chahiye toh batayein.",
    },
}


def _pick_language(lang_map: dict[str, str], language: str) -> str:
    if language in lang_map:
        return language
    if language in ("hi_deva", "mixed") and "hi_latn" in lang_map:
        return "hi_latn"
    return "en"


def _render_template(template_key: str, facts: dict, language: str) -> str:
    """Guaranteed-safe deterministic template rendering."""
    if template_key not in TEMPLATES:
        raise ValueError(f"Unknown reply template_key: {template_key!r}")

    f = dict(facts or {})
    lang = _pick_language(TEMPLATES[template_key], language)

    if template_key == "track_status":
        f.setdefault("status", "in progress")
        parts = [TEMPLATES["track_status"][lang].format(**f)]
        if f.get("courier"):
            parts.append(f"Courier: {f['courier']}." if lang == "en" else f"Courier: {f['courier']}.")
        if f.get("delivered_date"):
            parts.append(
                f"Delivered on: {f['delivered_date']}." if lang == "en" else f"Deliver hua: {f['delivered_date']}."
            )
        elif f.get("eta"):
            parts.append(
                f"Estimated delivery: {f['eta']}." if lang == "en" else f"Anumanit delivery: {f['eta']}."
            )
        return " ".join(parts)

    return TEMPLATES[template_key][lang].format(**f)


def compose_reply(
    plan: ReplyPlan,
    use_llm_rephrase: bool = False,
    budget: ModelCallBudget | None = None,
) -> str:
    """Render template safely, optionally rephrasing via LLM with verifier fallback."""
    fallback = _render_template(plan.template_key, plan.facts, plan.language)
    if not use_llm_rephrase:
        return fallback
    if budget is not None and not budget.try_consume():
        return fallback

    prompt = (
        f"Rephrase this customer support reply naturally in language '{plan.language}'. "
        "Keep every order ID, amount, and date identical, and do NOT add any new numbers, dates, or order IDs.\n"
        f"Reply: {fallback}"
    )
    try:
        resp = llm.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.2,
            timeout=config.LLM_REPLY_TIMEOUT_SECONDS,
        )
        candidate = resp.get("content") if isinstance(resp, dict) else None
        if isinstance(candidate, str) and candidate.strip() and verify_reply(candidate.strip(), plan.facts):
            return candidate.strip()
        if isinstance(candidate, str) and candidate.strip():
            trace_mod.record_verifier_rejection(plan.template_key, candidate.strip())
    except Exception:
        pass
    return fallback
