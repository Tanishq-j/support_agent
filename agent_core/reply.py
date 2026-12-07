"""Phase 5 minimal template-based reply composer (upgraded with rephrase + verifier in Phase 6)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReplyPlan:
    """What the reply is allowed to say."""
    template_key: str
    facts: dict
    language: str = "en"


def compose_reply(plan: ReplyPlan) -> str:
    """Render a deterministic polite reply from plan.template_key and plan.facts."""
    key = plan.template_key
    facts = plan.facts or {}

    if key == "track_status":
        status = facts.get("status") or "in progress"
        parts = [f"Your order status is: {status}."]
        if facts.get("courier"):
            parts.append(f"Courier: {facts['courier']}.")
        if facts.get("delivered_date"):
            parts.append(f"Delivered on: {facts['delivered_date']}.")
        elif facts.get("eta"):
            parts.append(f"Estimated delivery: {facts['eta']}.")
        return " ".join(parts)

    if key == "refund_done":
        return (
            f"Your refund of {facts.get('amount')} for order {facts.get('order_id')} "
            f"has been processed (refund ID: {facts.get('refund_id')})."
        )

    if key == "refund_rejected":
        return (
            f"Your refund request for order {facts.get('order_id')} was not approved, "
            "so no refund has been issued."
        )

    if key == "refund_ineligible_handoff":
        return "We're unable to process this refund automatically, so a team member will review and follow up with you."

    if key == "not_found_or_not_owned":
        return (
            f"I couldn't find an order matching {facts.get('order_id')} under your account. "
            "A team member will follow up to help."
        )

    if key == "handoff_generic":
        return "I've passed your request to a support team member, and someone will follow up with you shortly."

    if key == "small_talk":
        return "Hello! I can help you track a Basket Lane order or check on a refund. How can I help today?"

    if key == "unclear_clarify":
        return "Could you please share your order ID (for example, BL-10001) and let me know if you'd like to track it or request a refund?"

    raise ValueError(f"Unknown reply template_key: {key!r}")
