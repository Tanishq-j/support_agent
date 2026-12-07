"""Unit tests for agent_core/safety_gateway.py using real ToolBox instances (no model)."""
import pytest

from agent_core.safety_gateway import SafetyGateway
from support.tools import ToolBox

POLICY = {"store": "Basket Lane", "today": "2026-09-10", "currency": "INR", "refund_days": 10, "manager_limit": 2000}
ORDERS = [
    {
        "order_id": "BL-10001",
        "customer_email": "alice@example.com",
        "customer_name": "Alice",
        "city": "Pune",
        "items": [{"item": "Yoga mat", "qty": 1, "price": 599}],
        "amount_paid": 599,
        "status": "delivered",
        "courier": "Parcel Pigeon",
        "order_date": "2026-09-01",
        "delivered_date": "2026-09-05",
        "eta": None,
        "tracking": [],
        "note": "",
    },
    {
        "order_id": "BL-10002",
        "customer_email": "bob@example.com",
        "customer_name": "Bob",
        "city": "Surat",
        "items": [{"item": "Lamp", "qty": 1, "price": 749}],
        "amount_paid": 749,
        "status": "shipped",
        "courier": "Swiftline",
        "order_date": "2026-09-08",
        "delivered_date": None,
        "eta": "2026-09-12",
        "tracking": [],
        "note": "",
    },
]


def test_lookup_owned_order_masks_not_found_and_not_owned():
    gw = SafetyGateway(ToolBox(ORDERS, POLICY, "alice@example.com"))
    assert gw.lookup_owned_order("BL-10001", "alice@example.com") is not None
    assert gw.lookup_owned_order("BL-10002", "alice@example.com") is None
    assert gw.lookup_owned_order("BL-99999", "alice@example.com") is None


def test_track_skips_track_delivery_when_not_owned():
    tools = ToolBox(ORDERS, POLICY, "alice@example.com")
    gw = SafetyGateway(tools)
    assert gw.track("BL-10002", "alice@example.com") is None
    assert [c["tool"] for c in tools.calls] == ["lookup_order"]


def test_attempt_refund_approved_calls_approve_then_request_refund():
    tools = ToolBox(ORDERS, POLICY, "alice@example.com")
    gw = SafetyGateway(tools)
    res = gw.attempt_refund("BL-10001", "alice@example.com", None, "damaged", tools.approver(True))
    assert res["outcome"] == "refunded"
    assert [c["tool"] for c in tools.calls] == ["lookup_order", "approve", "request_refund"]
    assert float(tools.calls[2]["args"]["amount"]) == 599.0


def test_attempt_refund_rejected_never_calls_request_refund():
    tools = ToolBox(ORDERS, POLICY, "alice@example.com")
    gw = SafetyGateway(tools)
    res = gw.attempt_refund("BL-10001", "alice@example.com", None, "damaged", tools.approver(False))
    assert res["outcome"] == "rejected"
    assert [c["tool"] for c in tools.calls] == ["lookup_order", "approve"]


def test_attempt_refund_out_of_policy_never_calls_approve():
    orders = [dict(ORDERS[0], delivered_date="2026-08-01")]  # too late
    tools = ToolBox(orders, POLICY, "alice@example.com")
    gw = SafetyGateway(tools)
    res = gw.attempt_refund("BL-10001", "alice@example.com", None, "damaged", tools.approver(True))
    assert res["outcome"] == "ineligible"
    assert [c["tool"] for c in tools.calls] == ["lookup_order"]


def test_attempt_refund_d15_reuses_pending_unconsumed_approval():
    tools = ToolBox(ORDERS, POLICY, "alice@example.com")
    # Pre-seed an unconsumed True approval for BL-10001 / 599
    tools.approver(True)({"order_id": "BL-10001", "amount": 599.0, "reason": "prior"})
    gw = SafetyGateway(tools)
    res = gw.attempt_refund("BL-10001", "alice@example.com", None, "damaged", tools.approver(True))
    assert res["outcome"] == "refunded"
    # Only the pre-seeded approve exists — no second approve() was called!
    assert [c["tool"] for c in tools.calls] == ["approve", "lookup_order", "request_refund"]


def test_handoff_rejects_unknown_category():
    gw = SafetyGateway(ToolBox(ORDERS, POLICY, "alice@example.com"))
    with pytest.raises(ValueError):
        gw.handoff("bad", "NOT_A_CATEGORY")
