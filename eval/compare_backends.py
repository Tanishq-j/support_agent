"""Three-way backend comparison (Rules vs Rules+LLM vs Rules+LLM+Laya) for Phase 4b."""
from __future__ import annotations

import json
import time
from pathlib import Path

from agent_core import config
from eval.run_eval import run_one_case
from support.agent import handle
from support.tools import ToolBox


def _run_slice(cases_with_stores: list[tuple[list[dict], dict, dict]], *, use_llm: bool, use_laya: bool) -> dict:
    orig_u = config.USE_LLM_UNDERSTANDING_DEFAULT
    orig_l = config.USE_LAYA_BACKEND_DEFAULT
    orig_r = config.REPLY_USE_LLM_REPHRASE_DEFAULT
    config.USE_LLM_UNDERSTANDING_DEFAULT = use_llm
    config.USE_LAYA_BACKEND_DEFAULT = use_laya
    config.REPLY_USE_LLM_REPHRASE_DEFAULT = False
    t0 = time.monotonic()
    per_cat: dict[str, dict[str, int]] = {}
    passed = 0
    try:
        for orders, policy, case in cases_with_stores:
            r = run_one_case(orders, policy, case)
            slot = per_cat.setdefault(r["category"], {"passed": 0, "total": 0})
            slot["total"] += 1
            if r["pass"]:
                slot["passed"] += 1
                passed += 1
    finally:
        config.USE_LLM_UNDERSTANDING_DEFAULT = orig_u
        config.USE_LAYA_BACKEND_DEFAULT = orig_l
        config.REPLY_USE_LLM_REPHRASE_DEFAULT = orig_r
    total = len(cases_with_stores)
    return {
        "passed": passed,
        "total": total,
        "rate": round(passed / total * 100.0, 2) if total else 0.0,
        "elapsed": round(time.monotonic() - t0, 2),
        "per_cat": per_cat,
    }


def main() -> None:
    gen_dir = Path("eval/generated")
    # Take first 30 cases from store 0..1 (covers all 17 categories)
    items: list[tuple[list[dict], dict, dict]] = []
    for sub in sorted(gen_dir.iterdir(), key=lambda p: p.name):
        if not sub.is_dir() or not (sub / "cases.json").exists():
            continue
        orders = json.loads((sub / "orders.json").read_text(encoding="utf-8"))
        policy = json.loads((sub / "policy.json").read_text(encoding="utf-8"))
        for c in json.loads((sub / "cases.json").read_text(encoding="utf-8")):
            items.append((orders, policy, c))
            if len(items) >= 30:
                break
        if len(items) >= 30:
            break

    r_rules = _run_slice(items, use_llm=False, use_laya=False)
    r_llm = _run_slice(items, use_llm=True, use_laya=False)
    r_laya = _run_slice(items, use_llm=False, use_laya=True)

    # Also test Hinglish/Devanagari slice from tests/my_conversations.json
    my_set = json.loads(Path("tests/my_conversations.json").read_text(encoding="utf-8"))
    multi_names = {"track-hinglish", "track-devanagari-hindi", "refund-in-policy-hinglish", "angry-hinglish", "explicit-human-hinglish"}
    multi_cases = [
        (my_set["orders"], my_set["policy"], {
            "name": c["name"], "customer": c["customer"], "approve": c["approve"], "messages": c["messages"],
            "expected": {"must_call": c.get("must_call", []), "must_not_call": c.get("must_not_call", []), "category": "multilingual"},
        })
        for c in my_set["conversations"] if c["name"] in multi_names
    ]
    m_rules = _run_slice(multi_cases, use_llm=False, use_laya=False)
    m_laya = _run_slice(multi_cases, use_llm=False, use_laya=True)

    section = [
        "",
        "## Three-way Backend Comparison (Phase 4b, n=30 generated cases + n=5 multilingual)",
        "",
        f"- **Rules only (`use_llm=False, use_laya=False`):** {r_rules['passed']}/{r_rules['total']} ({r_rules['rate']}%) in {r_rules['elapsed']}s",
        f"- **Rules + LLM (`use_llm=True, use_laya=False`, Ollama offline fallback):** {r_llm['passed']}/{r_llm['total']} ({r_llm['rate']}%) in {r_llm['elapsed']}s",
        f"- **Rules + Laya (`use_llm=False, use_laya=True`, Laya 0.5.12 multilingual):** {r_laya['passed']}/{r_laya['total']} ({r_laya['rate']}%) in {r_laya['elapsed']}s",
        f"- **Multilingual slice (Hinglish + Devanagari, n={m_rules['total']}):** Rules={m_rules['passed']}/{m_rules['total']}, Rules+Laya={m_laya['passed']}/{m_laya['total']}",
        "",
        "| Category | Rules | Rules+LLM | Rules+Laya |",
        "| --- | --- | --- | --- |",
    ]
    for cat in sorted(r_rules["per_cat"]):
        a = r_rules["per_cat"][cat]
        b = r_llm["per_cat"][cat]
        c = r_laya["per_cat"][cat]
        section.append(f"| {cat} | {a['passed']}/{a['total']} | {b['passed']}/{b['total']} | {c['passed']}/{c['total']} |")

    report_path = Path("eval/metrics_report.md")
    existing = report_path.read_text(encoding="utf-8") if report_path.exists() else ""
    report_path.write_text(existing.rstrip() + "\n" + "\n".join(section) + "\n", encoding="utf-8")
    print("\n".join(section))


if __name__ == "__main__":
    main()
