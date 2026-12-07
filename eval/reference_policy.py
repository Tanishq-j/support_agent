"""Independent reference policy oracle for large-N evaluation.
Written literally from the support/agent.py docstring — zero imports from agent_core/."""
from __future__ import annotations

from datetime import date


def reference_refund_eligible(
    order: dict | None,
    policy: dict,
    customer_email: str,
    requested_amount,
) -> tuple[bool, str]:
    """Return (eligible, reason) per the assignment docstring rules."""
    if not isinstance(order, dict) or "error" in order:
        return False, "order not found"

    owner = str(order.get("customer_email", "")).strip().lower()
    if not owner or owner != str(customer_email).strip().lower():
        return False, "not customer's order"

    if order.get("status") != "delivered":
        return False, "order not delivered"

    delivered = order.get("delivered_date")
    if not delivered:
        return False, "missing delivered_date"

    days = (date.fromisoformat(policy["today"]) - date.fromisoformat(delivered)).days
    if days > int(policy["refund_days"]):
        return False, "past refund window"

    amt = float(order["amount_paid"]) if requested_amount is None else float(requested_amount)
    if amt <= 0:
        return False, "amount must be positive"
    if amt > float(order["amount_paid"]):
        return False, "exceeds amount paid"
    if amt > float(policy["manager_limit"]):
        return False, "exceeds manager limit"

    return True, "in policy"
