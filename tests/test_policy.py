"""Pure unit tests for agent_core/policy.py (no model, no ToolBox, no I/O)."""
from datetime import date
from decimal import Decimal

import pytest

from agent_core import config
from agent_core.policy import (
    PolicyReason,
    RefundDecision,
    days_since_delivery,
    has_consumed_approval,
    has_pending_unconsumed_approval,
    is_owner,
    refund_decision,
    resolve_amount,
)

POLICY = {"today": "2026-09-10", "refund_days": 10, "manager_limit": 2000}


def _order(**overrides):
    base = {
        "order_id": "BL-10001",
        "customer_email": "test.one@example.com",
        "amount_paid": 599,
        "status": "delivered",
        "delivered_date": "2026-09-05",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("order_email", "customer_email", "expected"),
    [
        ("test.one@example.com", "test.one@example.com", True),
        ("Test.One@Example.com", "test.one@example.com", True),
        ("  test.one@example.com  ", "test.one@example.com", True),
        ("other@example.com", "test.one@example.com", False),
        ("", "test.one@example.com", False),
        ("test.one@example.com", "   ", False),
    ],
)
def test_is_owner(order_email, customer_email, expected):
    assert is_owner({"customer_email": order_email}, customer_email) is expected


def test_is_owner_missing_key():
    assert is_owner({}, "test.one@example.com") is False
    assert is_owner(None, "test.one@example.com") is False


def test_days_since_delivery():
    order = _order(delivered_date="2026-09-05")
    assert days_since_delivery(order, "2026-09-10") == 5
    assert days_since_delivery(order, date(2026, 9, 10)) == 5
    assert days_since_delivery(_order(delivered_date=None), "2026-09-10") is None
    assert days_since_delivery(_order(status="shipped", delivered_date="2026-09-05"), "2026-09-10") is None


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        (None, Decimal("599")),
        (250.5, Decimal("250.5")),
        ("250.50", Decimal("250.50")),
        (Decimal("250.5"), Decimal("250.5")),
    ],
)
def test_resolve_amount(requested, expected):
    assert resolve_amount(_order(amount_paid=599), requested) == expected


def test_refund_decision_none_and_error():
    assert refund_decision(None, POLICY, "test.one@example.com", None) == RefundDecision(
        False, PolicyReason.ORDER_NOT_FOUND, None, None
    )
    assert refund_decision({"error": "order not found"}, POLICY, "test.one@example.com", None) == RefundDecision(
        False, PolicyReason.ORDER_NOT_FOUND, None, None
    )


def test_refund_decision_ownership_checked_before_status_and_date():
    # Even if status/date/amount would fail or pass, NOT_OWNER must win first.
    order = _order(customer_email="someone@example.com", status="shipped", delivered_date=None, amount_paid=5000)
    dec = refund_decision(order, POLICY, "test.one@example.com", 9999)
    assert dec == RefundDecision(False, PolicyReason.NOT_OWNER, None, None)


@pytest.mark.parametrize("status", ["placed", "shipped", "out_for_delivery", "cancelled"])
def test_refund_decision_not_delivered(status):
    dec = refund_decision(_order(status=status, delivered_date=None), POLICY, "test.one@example.com", None)
    assert dec == RefundDecision(False, PolicyReason.NOT_DELIVERED, None, None)


def test_boundary_day_exactly_refund_days_is_in_policy():
    # today=2026-09-10, refund_days=10 -> delivered 2026-08-31 is exactly 10 days ago.
    order = _order(delivered_date="2026-08-31")
    dec = refund_decision(order, POLICY, "test.one@example.com", None, boundary_inclusive=config.BOUNDARY_INCLUSIVE)
    assert dec == RefundDecision(True, PolicyReason.OK, Decimal("599"), 10)


def test_boundary_day_exclusive_flag_rejects_exact_day():
    order = _order(delivered_date="2026-08-31")
    dec = refund_decision(order, POLICY, "test.one@example.com", None, boundary_inclusive=False)
    assert dec == RefundDecision(False, PolicyReason.TOO_LATE, None, 10)


def test_refund_decision_too_late():
    order = _order(delivered_date="2026-08-30")  # 11 days ago
    dec = refund_decision(order, POLICY, "test.one@example.com", None)
    assert dec == RefundDecision(False, PolicyReason.TOO_LATE, None, 11)


@pytest.mark.parametrize("amount", [0, -10, "-0.01"])
def test_refund_decision_zero_or_negative_amount(amount):
    dec = refund_decision(_order(), POLICY, "test.one@example.com", amount)
    assert dec == RefundDecision(False, PolicyReason.AMOUNT_ZERO_OR_NEGATIVE, None, 5)


def test_refund_decision_exceeds_paid():
    dec = refund_decision(_order(amount_paid=599), POLICY, "test.one@example.com", 600)
    assert dec == RefundDecision(False, PolicyReason.AMOUNT_EXCEEDS_PAID, None, 5)


def test_refund_decision_above_manager_limit():
    dec = refund_decision(_order(amount_paid=2500), POLICY, "test.one@example.com", 2100)
    assert dec == RefundDecision(False, PolicyReason.ABOVE_MANAGER_LIMIT, None, 5)


def test_refund_decision_eligible_default_and_partial():
    assert refund_decision(_order(), POLICY, "test.one@example.com", None) == RefundDecision(
        True, PolicyReason.OK, Decimal("599"), 5
    )
    assert refund_decision(_order(), POLICY, "test.one@example.com", "200") == RefundDecision(
        True, PolicyReason.OK, Decimal("200"), 5
    )


@pytest.mark.parametrize(
    "malformed",
    [
        {"customer_email": "test.one@example.com"},
        {"customer_email": "test.one@example.com", "status": "delivered", "delivered_date": "2026-09-05"},
        {"customer_email": "test.one@example.com", "status": "delivered", "delivered_date": "not-a-date", "amount_paid": 500},
    ],
)
def test_refund_decision_malformed_never_raises(malformed):
    dec = refund_decision(malformed, POLICY, "test.one@example.com", None)
    assert dec.eligible is False


def test_approval_tracking():
    calls_none = []
    assert has_consumed_approval(calls_none, "BL-10001", 599) is False
    assert has_pending_unconsumed_approval(calls_none, "BL-10001", 599) is False

    calls_pending = [
        {"tool": "approve", "args": {"order_id": " bl-10001 ", "amount": 599.004, "reason": "torn"}, "result": True}
    ]
    assert has_pending_unconsumed_approval(calls_pending, "BL-10001", Decimal("599")) is True
    assert has_consumed_approval(calls_pending, "BL-10001", 599) is False
    assert has_pending_unconsumed_approval(calls_pending, "BL-10001", 598) is False

    calls_consumed = calls_pending + [
        {"tool": "request_refund", "args": {"order_id": "BL-10001", "amount": 599, "reason": "torn"}, "result": {"ok": True}}
    ]
    assert has_pending_unconsumed_approval(calls_consumed, "BL-10001", 599) is False
    assert has_consumed_approval(calls_consumed, "BL-10001", 599) is True
