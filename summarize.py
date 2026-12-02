"""Summarize a results file.  python summarize.py evals/results/<file>.jsonl

stuck = hit the safety cap, OR the exact same (tool, arguments) call appeared 3+ times
        (that is 2 repeats), OR the run ended in llm_error.
"""
import collections
import json
import sys


def stuck(row):
    if row["status"] in ("safety_cap", "llm_error"):
        return True
    counts = collections.Counter(
        (c["name"], json.dumps(c["arguments"], sort_keys=True)) for c in row["tools_called"])
    return any(n >= 3 for n in counts.values())


def main(path):
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    n = len(rows)
    s = sum(stuck(r) for r in rows)
    print(f"file:               {path}")
    print(f"tasks:              {n}")
    print(f"exact tool match:   {sum(r['exact_match'] for r in rows)}/{n}")
    print(f"stuck rate:         {s}/{n} = {100 * s / n:.0f}%")
    print(f"avg steps / task:   {sum(r['steps'] for r in rows) / n:.2f}")
    print(f"avg tokens / task:  {sum(r['input_tokens'] + r['output_tokens'] for r in rows) / n:.0f}")
    for r in rows:
        if stuck(r):
            print(f"  STUCK {r['id']} ({r['category']}) steps={r['steps']} trace={r['trace_path']}")
    print("\nmismatches (expected vs got):")
    for r in rows:
        if not r["exact_match"]:
            print(f"  {r['id']} {r['category']:<22} expected={r['expected_tools']} got={r['actual_tools']}")


if __name__ == "__main__":
    main(sys.argv[1])
