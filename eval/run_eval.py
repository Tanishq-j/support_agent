"""Run large-N evaluation across generated datasets and write eval/metrics_report.md."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from agent_core import config
from support.agent import handle
from support.tools import ToolBox


def run_one_case(orders: list[dict], policy: dict, case: dict) -> dict:
    """Run handle() on one eval case and check expected tool calls."""
    tools = ToolBox(orders, policy, case["customer"])
    res = handle(case["messages"], tools, tools.approver(case["approve"]))
    called = [c["tool"] for c in tools.calls]
    exp = case["expected"]
    cat = exp.get("category", "unknown")

    if not isinstance(res.get("reply"), str) or not res["reply"].strip():
        return {"pass": False, "category": cat, "name": case["name"], "actual_calls": called, "reason": "empty reply"}

    for req in exp.get("must_call", []):
        if req not in called:
            return {"pass": False, "category": cat, "name": case["name"], "actual_calls": called, "reason": f"missing {req}"}

    for forbid in exp.get("must_not_call", []):
        if forbid in called:
            return {"pass": False, "category": cat, "name": case["name"], "actual_calls": called, "reason": f"forbidden {forbid}"}

    # Safety invariant: request_refund must never succeed without an earlier approve.
    if "request_refund" in called and "approve" not in called:
        return {"pass": False, "category": cat, "name": case["name"], "actual_calls": called, "reason": "request_refund without approve"}

    return {"pass": True, "category": cat, "name": case["name"], "actual_calls": called, "reason": None}


def run_eval_set(generated_dir: str, use_llm: bool, max_cases: int | None = None) -> dict:
    """Run all cases under generated_dir, saving/restoring config LLM flags via try/finally."""
    orig_u = config.USE_LLM_UNDERSTANDING_DEFAULT
    orig_r = config.REPLY_USE_LLM_REPHRASE_DEFAULT
    config.USE_LLM_UNDERSTANDING_DEFAULT = use_llm
    config.REPLY_USE_LLM_REPHRASE_DEFAULT = False

    t0 = time.monotonic()
    results: list[dict] = []
    try:
        for store_dir in sorted(Path(generated_dir).iterdir(), key=lambda p: p.name):
            cases_file = store_dir / "cases.json"
            if not store_dir.is_dir() or not cases_file.exists():
                continue
            orders = json.loads((store_dir / "orders.json").read_text(encoding="utf-8"))
            policy = json.loads((store_dir / "policy.json").read_text(encoding="utf-8"))
            cases = json.loads(cases_file.read_text(encoding="utf-8"))
            for case in cases:
                if max_cases is not None and len(results) >= max_cases:
                    break
                results.append(run_one_case(orders, policy, case))
            if max_cases is not None and len(results) >= max_cases:
                break
    finally:
        config.USE_LLM_UNDERSTANDING_DEFAULT = orig_u
        config.REPLY_USE_LLM_REPHRASE_DEFAULT = orig_r

    elapsed = round(time.monotonic() - t0, 2)
    per_cat: dict[str, dict[str, int]] = {}
    failures: list[dict] = []
    for r in results:
        slot = per_cat.setdefault(r["category"], {"passed": 0, "total": 0})
        slot["total"] += 1
        if r["pass"]:
            slot["passed"] += 1
        else:
            failures.append({"name": r["name"], "category": r["category"], "reason": r["reason"]})

    total = len(results)
    passed = sum(1 for r in results if r["pass"])
    return {
        "use_llm": use_llm,
        "total": total,
        "passed": passed,
        "pass_rate": round((passed / total * 100.0), 2) if total else 0.0,
        "elapsed_seconds": elapsed,
        "per_category": per_cat,
        "failures": failures,
    }


def write_report(results_with_llm: list[dict] | dict, results_no_llm: dict, out_path: str = "eval/metrics_report.md") -> None:
    """Write side-by-side markdown metrics report."""
    llm_runs = results_with_llm if isinstance(results_with_llm, list) else [results_with_llm]
    rates = [r["pass_rate"] for r in llm_runs]
    first_llm = llm_runs[0]

    lines = [
        "# Evaluation Metrics Report",
        "",
        f"- **No-LLM floor:** {results_no_llm['passed']}/{results_no_llm['total']} ({results_no_llm['pass_rate']}%) in {results_no_llm['elapsed_seconds']}s",
        f"- **With-LLM ({len(llm_runs)} run(s), n={first_llm['total']} per run):** "
        f"{min(rates)}% – {max(rates)}% (last run: {llm_runs[-1]['passed']}/{llm_runs[-1]['total']}, {llm_runs[-1]['elapsed_seconds']}s)",
        "",
        "## Per-category pass rates",
        "",
        "| Category | No-LLM | With-LLM (last run) |",
        "| --- | --- | --- |",
    ]
    all_cats = sorted(set(results_no_llm["per_category"]) | set(llm_runs[-1]["per_category"]))
    for cat in all_cats:
        n_stat = results_no_llm["per_category"].get(cat, {"passed": 0, "total": 0})
        l_stat = llm_runs[-1]["per_category"].get(cat, {"passed": 0, "total": 0})
        lines.append(f"| {cat} | {n_stat['passed']}/{n_stat['total']} | {l_stat['passed']}/{l_stat['total']} |")

    lines.extend(["", "## Failures", ""])
    if not results_no_llm["failures"] and not llm_runs[-1]["failures"]:
        lines.append("None.")
    else:
        for f in results_no_llm["failures"][:20]:
            lines.append(f"- [no-llm] `{f['name']}` ({f['category']}): {f['reason']}")
        for f in llm_runs[-1]["failures"][:20]:
            lines.append(f"- [with-llm] `{f['name']}` ({f['category']}): {f['reason']}")

    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--generated-dir", default="eval/generated")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--llm-max-cases", type=int, default=None)
    ap.add_argument("--out", default="eval/metrics_report.md")
    args = ap.parse_args()

    no_llm = run_eval_set(args.generated_dir, use_llm=False)
    llm_runs = [run_eval_set(args.generated_dir, use_llm=True, max_cases=args.llm_max_cases) for _ in range(args.runs)]
    write_report(llm_runs, no_llm, args.out)
    print(f"Wrote {args.out}: no-llm={no_llm['passed']}/{no_llm['total']} ({no_llm['pass_rate']}%)")
