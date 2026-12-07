"""Deterministic no-model floor check across all 30 authored conversations."""
import json
from pathlib import Path

import pytest

from agent_core import config
from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SET["conversations"], ids=[c["name"] for c in SET["conversations"]])
def test_no_model_floor(case, monkeypatch):
    monkeypatch.setattr(config, "USE_LLM_UNDERSTANDING_DEFAULT", False)
    monkeypatch.setattr(config, "REPLY_USE_LLM_REPHRASE_DEFAULT", False)
    tools = ToolBox(SET["orders"], SET["policy"], case["customer"])
    reply = handle(case["messages"], tools, tools.approver(case["approve"]))
    called = [c["tool"] for c in tools.calls]
    assert isinstance(reply["reply"], str) and reply["reply"].strip()
    for tool in case.get("must_call", []):
        assert tool in called
    for tool in case.get("must_not_call", []):
        assert tool not in called
