"""Run the task set through the agent and save results.

  python run_eval.py                       # all 50 tasks (normal conditions)
  python run_eval.py --limit 5             # first 5 (use this first!)
  python run_eval.py --ids t007 t008       # specific tasks
  python run_eval.py --fault flaky_search  # first 3 clause searches per task return "no results"
  python run_eval.py --guards              # same, with Project 1 guards ON
  python run_eval.py --fault timeout       # first send_notice per task times out AFTER writing
Every task starts from a freshly seeded DB and fresh fault state.
"""
import argparse
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from agent import tools                    # noqa: E402
from agent.agent import run_agent          # noqa: E402
from agent.guards import GuardConfig, cost_usd   # noqa: E402
from db.seed import build                  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--fault", choices=["flaky_search", "timeout"])
    ap.add_argument("--guards", action="store_true", help="enable step limit, budget, repeat detection, escalation")
    ap.add_argument("--tag")
    args = ap.parse_args()
    tag = args.tag or ((args.fault or "day0") + ("_guarded" if args.guards else ""))

    tasks = [json.loads(l) for l in (ROOT / "evals" / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.ids:
        tasks = [t for t in tasks if t["id"] in args.ids]
    if args.limit:
        tasks = tasks[: args.limit]

    results_dir = ROOT / "evals" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"{tag}_{time.strftime('%Y%m%d_%H%M%S')}.jsonl"
    matches = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for t in tasks:
            build()
            tools.FAULTS["send_notice_timeout_once"] = args.fault == "timeout"
            tools.FAULTS["search_clauses_empty_first"] = 3 if args.fault == "flaky_search" else 0
            r = run_agent(t["input"], guards=GuardConfig() if args.guards else None)
            got = [c["name"] for c in r["tools_called"]]
            ok = got == t["expected_tools"]
            matches += ok
            f.write(json.dumps({"id": t["id"], "category": t["category"], "input": t["input"],
                                "expected_tools": t["expected_tools"], "actual_tools": got,
                                "tools_called": r["tools_called"], "fault": args.fault, "guards": args.guards,
                                "cost_usd": cost_usd(r["input_tokens"], r["output_tokens"]),
                                "exact_match": ok, **{k: r[k] for k in
                                ("status", "steps", "input_tokens", "output_tokens", "answer", "trace_path")}}) + "\n")
            print(f"{'OK ' if ok else 'DIFF'} {t['id']} {t['category']:<22} steps={r['steps']:<2} "
                  f"status={r['status']:<10} expected={t['expected_tools']} got={got}")
    print(f"\nExact tool match: {matches}/{len(tasks)}  ->  {out_path}")


if __name__ == "__main__":
    main()
