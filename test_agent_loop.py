"""Agent loop, tracing and Project 1 guards, tested with a scripted fake Groq client."""
import json, pathlib, sqlite3, sys
from types import SimpleNamespace as NS
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent import tools
from agent.agent import run_agent
from agent.guards import GuardConfig
from db.seed import build

def call(id, name, args): return NS(id=id, function=NS(name=name, arguments=json.dumps(args)))
def reply(content=None, calls=None):
    return NS(choices=[NS(message=NS(content=content, tool_calls=calls),
                          finish_reason="tool_calls" if calls else "stop")],
              usage=NS(prompt_tokens=100, completion_tokens=20))

class FakeGroq:
    def __init__(self, script):
        self.script = list(script)
        self.chat = NS(completions=NS(create=lambda **kw: self.script.pop(0)))

def same_search(n):   # the agent keeps repeating the identical search
    return [reply(calls=[call(str(i), "search_clauses", {"lease_id": "L-1004", "clause_type": "subletting"})]) for i in range(n)]

def tickets():
    con = sqlite3.connect(tools.DB_PATH)
    rows = con.execute("SELECT source, lease_id, reason, trace_path, transcript FROM review_tickets").fetchall()
    con.close()
    return rows

# --- normal run, guards off ---
build()
script = [reply(calls=[call("a", "get_lease", {"lease_id": "L-1001"})]),
          reply(calls=[call("b", "send_notice", {"lease_id": "L-1001", "notice_type": "renewal"})]),
          reply(content="Renewal notice sent.")]
r = run_agent("Send the renewal notice for lease L-1001.", client=FakeGroq(script), model="fake")
assert r["status"] == "completed" and r["steps"] == 3
assert [c["name"] for c in r["tools_called"]] == ["get_lease", "send_notice"]
assert r["input_tokens"] == 300 and r["output_tokens"] == 60
assert [e["kind"] for e in json.load(open(r["trace_path"]))["events"]].count("tool_call") == 2

# --- guards off: only the emergency cap ---
r = run_agent("loop", client=FakeGroq(same_search(5)), model="fake", max_iters=5)
assert r["status"] == "safety_cap" and r["steps"] == 5

# --- malformed tool-call JSON must not crash ---
bad = [reply(calls=[NS(id="x", function=NS(name="get_lease", arguments="{not json"))]), reply(content="ok")]
assert run_agent("bad", client=FakeGroq(bad), model="fake")["status"] == "completed"

# --- guard: repeat detection (3rd identical call is blocked, not executed) ---
build()
r = run_agent("What does lease L-1004 say about subletting?", client=FakeGroq(same_search(10)),
              model="fake", guards=GuardConfig(max_steps=10, budget_usd=1.0, max_repeats=2))
assert r["status"] == "escalated_repeat", r["status"]
assert len(r["tools_called"]) == 2                      # 3rd call never executed
assert "ticket #" in r["answer"]
t = tickets()
assert len(t) == 1 and t[0][0] == "guard" and t[0][1] == "L-1004"
assert t[0][3] and "search_clauses" in t[0][4]          # ticket carries trace path + conversation
kinds = [e["kind"] for e in json.load(open(r["trace_path"]))["events"]]
assert kinds[-1] == "escalated"                         # trace records the escalation

# --- guard: step limit (calls differ each time, so repeat detection can't catch it) ---
build()
varied = [reply(calls=[call(str(i), "search_clauses", {"lease_id": f"L-10{i:02d}", "clause_type": "pet"})]) for i in range(1, 12)]
r = run_agent("loopy", client=FakeGroq(varied), model="fake",
              guards=GuardConfig(max_steps=3, budget_usd=1.0, max_repeats=2))
assert r["status"] == "escalated_step_limit" and r["steps"] == 3

# --- guard: cost budget ---
build()
r = run_agent("pricey", client=FakeGroq(varied), model="fake",
              guards=GuardConfig(max_steps=10, budget_usd=2e-5, max_repeats=2))
assert r["status"] == "escalated_budget" and r["steps"] == 2, (r["status"], r["steps"])

# --- guards on, normal task: untouched ---
build()
script = [reply(calls=[call("a", "get_lease", {"lease_id": "L-1002"})]), reply(content="Lease details...")]
r = run_agent("Show lease L-1002", client=FakeGroq(script), model="fake", guards=GuardConfig())
assert r["status"] == "completed" and not tickets()
print("Agent loop, tracing and guards OK")
