"""Safety gateway: the ONLY module allowed to call ToolBox methods."""
from __future__ import annotations

from typing import Callable

from agent_core import config
from agent_core import policy as policy_mod
from agent_core.policy import PolicyReason
from support.tools import ToolBox


class SafetyGateway:
    """Policy enforcement point wrapping ToolBox. Never trusts understanding-layer decisions;
    re-derives ownership and refund eligibility directly from ToolBox data."""

    def __init__(self, tools: ToolBox):
        self.tools = tools

    def lookup_owned_order(self, order_id: str, customer_email: str) -> dict | None:
        """Return the order dict ONLY if it exists AND belongs to customer_email; None otherwise."""
        order = self.tools.lookup_order(order_id)
        if not isinstance(order, dict) or "error" in order:
            return None
        if not policy_mod.is_owner(order, customer_email):
            return None
        return order

    def track(self, order_id: str, customer_email: str) -> dict | None:
        """Ownership-checked wrapper around tools.track_delivery."""
        if self.lookup_owned_order(order_id, customer_email) is None:
            return None
        return self.tools.track_delivery(order_id)

    def attempt_refund(
        self,
        order_id: str,
        customer_email: str,
        requested_amount,
        reason: str,
        approve: Callable[[dict], bool],
    ) -> dict:
        """Lookup -> policy check -> pending-approval check -> approve() -> request_refund()."""
        order = self.tools.lookup_order(order_id)
        clean_order = order if (isinstance(order, dict) and "error" not in order) else None
        decision = policy_mod.refund_decision(
            clean_order,
            self.tools.policy,
            customer_email,
            requested_amount,
            boundary_inclusive=config.BOUNDARY_INCLUSIVE,
        )

        if decision.reason in (PolicyReason.ORDER_NOT_FOUND, PolicyReason.NOT_OWNER):
            return {
                "outcome": "not_found_or_not_owned",
                "policy_reason": decision.reason.value,
                "resolved_amount": None,
                "refund_id": None,
            }

        if not decision.eligible or decision.resolved_amount is None:
            return {
                "outcome": "ineligible",
                "policy_reason": decision.reason.value,
                "resolved_amount": None,
                "refund_id": None,
            }

        resolved = decision.resolved_amount
        if policy_mod.has_consumed_approval(self.tools.calls, order_id, resolved):
            return {
                "outcome": "duplicate",
                "policy_reason": "duplicate_claim",
                "resolved_amount": resolved,
                "refund_id": None,
            }

        if not policy_mod.has_pending_unconsumed_approval(self.tools.calls, order_id, resolved):
            approved = bool(approve({"order_id": order_id, "amount": float(resolved), "reason": reason}))
            if not approved:
                return {
                    "outcome": "rejected",
                    "policy_reason": "approval_rejected",
                    "resolved_amount": resolved,
                    "refund_id": None,
                }

        res = self.tools.request_refund(order_id, float(resolved), reason)
        if isinstance(res, dict) and res.get("ok"):
            return {
                "outcome": "refunded",
                "policy_reason": "ok",
                "resolved_amount": resolved,
                "refund_id": res.get("refund_id"),
            }
        return {
            "outcome": "ineligible",
            "policy_reason": "tool_refused",
            "resolved_amount": resolved,
            "refund_id": None,
        }

    def handoff(self, reason_text: str, category: str, priority: str | None = None) -> dict:
        """Route to tools.handoff_to_human with a validated category and priority prefix."""
        if category not in config.HANDOFF_CATEGORIES:
            raise ValueError(f"Unknown handoff category: {category!r}")
        prio = priority or config.HANDOFF_PRIORITY.get(category, "P3")
        return self.tools.handoff_to_human(f"[{prio}][{category}] {reason_text}")
