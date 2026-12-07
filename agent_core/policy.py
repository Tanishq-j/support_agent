"""Deterministic refund policy engine. Pure functions only: no I/O, no model calls, no ToolBox calls."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum


class PolicyReason(str, Enum):
    """Why a refund is or isn't in policy. Machine-readable — used for handoff categories and tests,
    never shown verbatim to a customer."""
    OK = "ok"
    NOT_OWNER = "not_owner"
    ORDER_NOT_FOUND = "order_not_found"
    NOT_DELIVERED = "not_delivered"
    TOO_LATE = "too_late"                      # delivered, but outside refund_days
    AMOUNT_ZERO_OR_NEGATIVE = "amount_zero_or_negative"
    AMOUNT_EXCEEDS_PAID = "amount_exceeds_paid"
    ABOVE_MANAGER_LIMIT = "above_manager_limit"


@dataclass(frozen=True)
class RefundDecision:
    """The policy engine's complete, self-contained answer for one refund request."""
    eligible: bool
    reason: PolicyReason
    resolved_amount: Decimal | None   # the amount to actually use with request_refund, if eligible
    days_since_delivery: int | None   # None if not delivered / no delivered_date


def _to_decimal(value: Decimal | float | str | int) -> Decimal:
    """Convert numeric/string input to Decimal via str() to avoid binary float artifacts."""
    if isinstance(value, bool):
        raise ValueError("bool is not a valid monetary amount")
    d = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    if not d.is_finite():
        raise InvalidOperation("non-finite decimal")
    return d


def _parse_date(value: date | str | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def is_owner(order: dict, customer_email: str) -> bool:
    """True iff order['customer_email'], case-insensitively and whitespace-trimmed, matches customer_email.
    An order dict with no 'customer_email' key, or either side being falsy/empty after trimming, returns False
    (never raises) — treat missing/garbled data as 'not the owner', never as 'owner'."""
    if not isinstance(order, dict) or not isinstance(customer_email, str):
        return False
    owner = order.get("customer_email")
    if not isinstance(owner, str):
        return False
    a, b = owner.strip().lower(), customer_email.strip().lower()
    return bool(a and b and a == b)


def days_since_delivery(order: dict, today: date | str) -> int | None:
    """Days from order['delivered_date'] to `today`. Returns None if order['delivered_date'] is
    None/missing/unparseable, or if order['status'] != 'delivered'."""
    if not isinstance(order, dict) or order.get("status") != "delivered":
        return None
    delivered = _parse_date(order.get("delivered_date"))
    today_date = _parse_date(today)
    if delivered is None or today_date is None:
        return None
    return (today_date - delivered).days


def resolve_amount(order: dict, requested_amount: Decimal | float | str | None) -> Decimal:
    """Per the docstring rule: 'If the customer names no amount, the amount is the full amount_paid.'
    - requested_amount is None -> Decimal(str(order['amount_paid'])).
    - Otherwise coerce to Decimal safely via str() and return as-is (validation is separate)."""
    if requested_amount is None:
        return _to_decimal(order["amount_paid"])
    return _to_decimal(requested_amount)


def refund_decision(
    order: dict | None,
    policy: dict,
    customer_email: str,
    requested_amount: Decimal | float | str | None,
    boundary_inclusive: bool = True,
) -> RefundDecision:
    """The ONE function that decides refund eligibility, checking branches in strict safety order."""
    if not isinstance(order, dict) or "error" in order:
        return RefundDecision(False, PolicyReason.ORDER_NOT_FOUND, None, None)

    if not is_owner(order, customer_email):
        return RefundDecision(False, PolicyReason.NOT_OWNER, None, None)

    if order.get("status") != "delivered":
        return RefundDecision(False, PolicyReason.NOT_DELIVERED, None, None)

    try:
        if not isinstance(policy, dict):
            return RefundDecision(False, PolicyReason.ORDER_NOT_FOUND, None, None)

        d = days_since_delivery(order, policy["today"])
        if d is None:
            return RefundDecision(False, PolicyReason.NOT_DELIVERED, None, None)

        refund_days = int(policy["refund_days"])
        # Docstring contract says "at most policy['refund_days']" (inclusive), whereas data/generate.py's
        # sample filter uses strict `<`. We follow the docstring by default (boundary_inclusive=True).
        too_late = d > refund_days if boundary_inclusive else d >= refund_days
        if too_late:
            return RefundDecision(False, PolicyReason.TOO_LATE, None, d)

        amount = resolve_amount(order, requested_amount)
        if amount <= 0:
            return RefundDecision(False, PolicyReason.AMOUNT_ZERO_OR_NEGATIVE, None, d)
        if amount > _to_decimal(order["amount_paid"]):
            return RefundDecision(False, PolicyReason.AMOUNT_EXCEEDS_PAID, None, d)
        if amount > _to_decimal(policy["manager_limit"]):
            return RefundDecision(False, PolicyReason.ABOVE_MANAGER_LIMIT, None, d)

        return RefundDecision(True, PolicyReason.OK, amount, d)
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return RefundDecision(False, PolicyReason.ORDER_NOT_FOUND, None, None)


def _same_refund_target(args: object, order_id: str, amount: Decimal) -> bool:
    if not isinstance(args, dict):
        return False
    try:
        arg_id = str(args.get("order_id", "")).strip().upper()
        arg_amt = _to_decimal(args["amount"])
        return bool(arg_id) and arg_id == order_id and abs(arg_amt - amount) < Decimal("0.01")
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return False


def _approval_counts(calls: list[dict], order_id: str, amount: Decimal | float | str) -> tuple[int, int]:
    """Return (granted_count, consumed_count) for (order_id, amount) in a ToolBox call log."""
    if not isinstance(calls, list) or not isinstance(order_id, str):
        return (0, 0)
    target_id = order_id.strip().upper()
    if not target_id:
        return (0, 0)
    try:
        target_amt = _to_decimal(amount)
    except (TypeError, ValueError, InvalidOperation):
        return (0, 0)

    granted = 0
    used = 0
    for c in calls:
        if not isinstance(c, dict) or not _same_refund_target(c.get("args"), target_id, target_amt):
            continue
        if c.get("tool") == "approve" and c.get("result") is True:
            granted += 1
        elif c.get("tool") == "request_refund" and isinstance(c.get("result"), dict) and c["result"].get("ok") is True:
            used += 1
    return (granted, used)


def has_consumed_approval(calls: list[dict], order_id: str, amount: Decimal | float | str) -> bool:
    """True iff an 'approve' call for this exact order_id+amount returned True AND was consumed by a
    successful 'request_refund' call for the same order_id+amount."""
    granted, used = _approval_counts(calls, order_id, amount)
    return granted > 0 and used >= granted


def has_pending_unconsumed_approval(calls: list[dict], order_id: str, amount: Decimal | float | str) -> bool:
    """True iff an 'approve' call for this exact order_id+amount returned True and has NOT yet been
    consumed by a successful request_refund call."""
    granted, used = _approval_counts(calls, order_id, amount)
    return granted > used
