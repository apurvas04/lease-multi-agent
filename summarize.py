"""Summarize a results file.  python summarize.py evals/results/<file>.jsonl

stuck       = hit the emergency cap, OR was stopped by a guard (status escalated_*),
              OR made the exact same (tool, args) call 3+ times.
escalated   = a guard stopped the task and created a human ticket.
unhandled   = stuck but NOT escalated (it ran away on its own).
llm errors  = API problem; reported separately, not counted as stuck.
"""
import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from agent.guards import cost_usd  # noqa: E402


def escalated(r): return r["status"].startswith("escalated")
def is_error(r): return r["status"] == "llm_error"


def is_stuck(r):
    if r["status"] == "safety_cap" or escalated(r):
        return True
    counts = collections.Counter(
        (c["name"], json.dumps(c["arguments"], sort_keys=True)) for c in r["tools_called"])
    return any(n >= 3 for n in counts.values())


def cost(r):
    return r.get("cost_usd", cost_usd(r["input_tokens"], r["output_tokens"]))


def main(path):
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    n = len(rows)
    stuck = [r for r in rows if is_stuck(r)]
    esc = [r for r in rows if escalated(r)]
    unhandled = [r for r in stuck if not escalated(r)]
    errors = [r for r in rows if is_error(r)]
    print(f"file:                    {path}")
    print(f"tasks:                   {n}")
    print(f"exact tool match:        {sum(r['exact_match'] for r in rows)}/{n}")
    print(f"stuck rate:              {len(stuck)}/{n} = {100 * len(stuck) / n:.0f}%")
    print(f"  escalated to human:    {len(esc)}")
    print(f"  unhandled (ran away):  {len(unhandled)}")
    print(f"llm errors:              {len(errors)}/{n}")
    print(f"avg steps / task:        {sum(r['steps'] for r in rows) / n:.2f}")
    print(f"avg cost / task:         ${sum(cost(r) for r in rows) / n:.6f}")
    print(f"total cost:              ${sum(cost(r) for r in rows):.6f}")
    if stuck:
        print(f"avg steps / stuck task:  {sum(r['steps'] for r in stuck) / len(stuck):.2f}")
        print(f"avg cost / stuck task:   ${sum(cost(r) for r in stuck) / len(stuck):.6f}")
    by_status = collections.Counter(r["status"] for r in rows)
    print("status counts:          ", dict(by_status))
    for r in stuck:
        print(f"  STUCK {r['id']} ({r['category']}) steps={r['steps']} status={r['status']} trace={r['trace_path']}")
    for r in errors:
        print(f"  ERROR {r['id']} ({r['category']}) steps={r['steps']} trace={r['trace_path']}")
    print("\nmismatches (expected vs got):")
    for r in rows:
        if not r["exact_match"]:
            print(f"  {r['id']} {r['category']:<22} expected={r['expected_tools']} got={r['actual_tools']}")


if __name__ == "__main__":
    main(sys.argv[1])
