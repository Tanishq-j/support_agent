"""Unit tests for agent_core/verifier.py, agent_core/reply.py, and ModelCallBudget."""
import pytest

import llm
from agent_core.reply import ReplyPlan, TEMPLATES, _render_template, compose_reply
from agent_core.trace import ModelCallBudget
from agent_core.verifier import verify_reply

SAMPLE_FACTS = {
    "track_status": {"status": "shipped", "courier": "Swiftline", "eta": "2026-09-12", "delivered_date": None},
    "refund_done": {"order_id": "BL-10001", "amount": "599", "refund_id": "RF-0001"},
    "refund_rejected": {"order_id": "BL-10001"},
    "refund_ineligible_handoff": {},
    "not_found_or_not_owned": {"order_id": "BL-10003"},
    "handoff_generic": {},
    "small_talk": {},
    "unclear_clarify": {},
    "midflow_cancelled": {},
}


@pytest.mark.parametrize("template_key", list(TEMPLATES.keys()))
@pytest.mark.parametrize("language", ["en", "hi_latn", "hi_deva"])
def test_all_templates_render_and_fallback_cleanly(template_key, language):
    rendered = _render_template(template_key, SAMPLE_FACTS[template_key], language)
    assert isinstance(rendered, str) and rendered.strip()
    if language == "hi_deva":
        assert rendered == _render_template(template_key, SAMPLE_FACTS[template_key], "hi_latn")


def test_verify_reply_allows_only_grounded_facts():
    facts = {"order_id": "BL-10001", "amount": "599", "eta": "2026-09-12"}
    assert verify_reply("Your refund of ₹599 for BL-10001 arrives by 2026-09-12.", facts) is True
    assert verify_reply("Your refund of ₹999 for BL-10001 is done.", facts) is False
    assert verify_reply("Your refund of ₹599 for BL-10001 arrives on 2026-09-15.", facts) is False
    assert verify_reply("Your refund of ₹599 for BL-99999 is done.", facts) is False


def test_compose_reply_llm_rephrase_accepts_verified_and_discards_unverified(monkeypatch):
    plan = ReplyPlan("refund_done", {"order_id": "BL-10001", "amount": "599", "refund_id": "RF-0001"}, "en")
    expected_fallback = _render_template(plan.template_key, plan.facts, plan.language)

    monkeypatch.setattr(llm, "chat", lambda *a, **kw: {"content": "Refund of ₹599 for BL-10001 is complete!"})
    assert compose_reply(plan, use_llm_rephrase=True) == "Refund of ₹599 for BL-10001 is complete!"

    # Model hallucinates an extra amount -> verifier rejects -> returns plain template
    monkeypatch.setattr(llm, "chat", lambda *a, **kw: {"content": "Refund of ₹599 plus ₹100 bonus for BL-10001!"})
    assert compose_reply(plan, use_llm_rephrase=True) == expected_fallback


def test_compose_reply_exhausted_budget_never_calls_llm(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("llm.chat should not be called when budget is exhausted")

    monkeypatch.setattr(llm, "chat", _boom)
    plan = ReplyPlan("small_talk", {}, "en")
    budget = ModelCallBudget(remaining=0)
    assert compose_reply(plan, use_llm_rephrase=True, budget=budget) == _render_template("small_talk", {}, "en")


def test_model_call_budget_try_consume():
    b = ModelCallBudget(remaining=2)
    assert b.try_consume() is True
    assert b.try_consume() is True
    assert b.try_consume() is False
    assert b.remaining == 0
