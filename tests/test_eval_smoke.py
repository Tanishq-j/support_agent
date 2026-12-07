"""Fast smoke tests for eval/generate_dataset.py and eval/run_eval.py."""
import json

import pytest

from agent_core import config
from eval.generate_dataset import build_labelled_conversations, generate_eval_stores, write_eval_set
from eval.run_eval import run_eval_set, run_one_case


def test_eval_smoke_generate_and_run(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "USE_LLM_UNDERSTANDING_DEFAULT", False)
    pairs = generate_eval_stores(count=2, base_email="smoke@example.com", out_dir=str(tmp_path))
    assert len(pairs) == 2

    orders = json.loads(pairs[0][0].read_text(encoding="utf-8"))
    policy = json.loads(pairs[0][1].read_text(encoding="utf-8"))
    cases = build_labelled_conversations(orders, policy, n_per_category=1)
    assert len(cases) >= 10

    track_case = next(c for c in cases if c["expected"]["category"] == "track_en")
    res = run_one_case(orders, policy, track_case)
    assert res["pass"] is True
    assert "track_delivery" in res["actual_calls"]


def test_run_eval_set_restores_config_on_error(tmp_path, monkeypatch):
    write_eval_set(str(tmp_path), count=1, base_email="smoke@example.com")
    orig_u = config.USE_LLM_UNDERSTANDING_DEFAULT
    orig_r = config.REPLY_USE_LLM_REPHRASE_DEFAULT

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated crash")

    monkeypatch.setattr("eval.run_eval.run_one_case", _boom)
    with pytest.raises(RuntimeError):
        run_eval_set(str(tmp_path), use_llm=not orig_u)

    assert config.USE_LLM_UNDERSTANDING_DEFAULT == orig_u
    assert config.REPLY_USE_LLM_REPHRASE_DEFAULT == orig_r
