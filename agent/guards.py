"""Project 1 guards: step limit, cost budget, repeat detection.

Set prices from Groq's pricing page for YOUR model (cost = tokens x price):
    set PRICE_IN_PER_M=0.075      (USD per 1M input tokens)
    set PRICE_OUT_PER_M=0.30      (USD per 1M output tokens)
Pick the budget from your normal runs, e.g. 3x the average task cost:
    set TASK_BUDGET_USD=0.0006
"""
import collections
import json
import os
from dataclasses import dataclass, field

PRICE_IN_PER_M = float(os.environ.get("PRICE_IN_PER_M", "0.075"))
PRICE_OUT_PER_M = float(os.environ.get("PRICE_OUT_PER_M", "0.30"))


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    return input_tokens / 1e6 * PRICE_IN_PER_M + output_tokens / 1e6 * PRICE_OUT_PER_M


@dataclass
class GuardConfig:
    max_steps: int = 10            # max LLM calls per task
    budget_usd: float = field(default_factory=lambda: float(os.environ.get("TASK_BUDGET_USD", "0.0006")))
    max_repeats: int = 2           # same (tool, args) allowed to REPEAT this many times


class Guard:
    def __init__(self, cfg: GuardConfig):
        self.cfg = cfg
        self.calls = collections.Counter()

    def before_llm_call(self, llm_calls: int, in_tok: int, out_tok: int):
        """Return (code, detail) if the task must stop before another LLM call, else None."""
        if llm_calls >= self.cfg.max_steps:
            return "step_limit", f"{llm_calls} LLM calls reached the limit of {self.cfg.max_steps}"
        spent = cost_usd(in_tok, out_tok)
        if spent >= self.cfg.budget_usd:
            return "budget", f"cost ${spent:.6f} reached the budget of ${self.cfg.budget_usd:.6f}"
        return None

    def before_tool_call(self, name: str, args):
        """Return (code, detail) if this exact call has now been repeated too often."""
        key = (name, json.dumps(args, sort_keys=True, default=str))
        self.calls[key] += 1
        if self.calls[key] > self.cfg.max_repeats:
            return "repeat", (f"identical call {name}({key[1]}) made {self.calls[key]} times "
                              f"(allowed repeats: {self.cfg.max_repeats})")
        return None
