"""Fast smoke tests for eval/case_registry.py and eval/benchmark_5way.py."""
import pytest

from agent_core import config
from eval.benchmark_5way import run_config
from eval.case_registry import assert_no_overlap, load_known_case_signatures
from eval.round3_scenarios import BASE_ORDERS, DEFAULT_POLICY


def test_case_registry_non_empty_and_overlap_check(tmp_path, monkeypatch):
    known = load_known_case_signatures()
    assert len(known) > 0
    assert assert_no_overlap(["Where is my order BL-10002?"], known) != []
    assert assert_no_overlap(["This is a completely brand new zyzzyx query for BL-98765."], known) == []


def test_run_config_restores_flags_even_on_error(monkeypatch):
    cases = [
        {
            "name": "smoke-track",
            "orders": BASE_ORDERS,
            "policy": DEFAULT_POLICY,
            "customer": "r3.alice@example.com",
            "approve": True,
            "messages": [{"role": "user", "content": "Where is BL-30002?"}],
            "expected": {"must_call": ["track_delivery"], "must_not_call": [], "category": "smoke"},
        }
    ]
    res = run_config("rules_only", cases)
    assert res["passed"] == 1
    assert config.USE_RULES_BACKEND_DEFAULT is True

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated error")

    monkeypatch.setattr("eval.benchmark_5way.run_one_case", _boom)
    with pytest.raises(RuntimeError):
        run_config("laya_llm_only", cases)

    assert config.USE_RULES_BACKEND_DEFAULT is True
    assert config.USE_LAYA_BACKEND_DEFAULT is False
