"""Checks the agent loop + tracing with a scripted fake Groq client. No API key needed."""
import json, pathlib, sys
from types import SimpleNamespace as NS
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent.agent import run_agent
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

build()
script = [
    reply(calls=[call("a", "get_lease", {"lease_id": "L-1001"})]),
    reply(calls=[call("b", "send_notice", {"lease_id": "L-1001", "notice_type": "renewal"})]),
    reply(content="Renewal notice sent."),
]
r = run_agent("Send the renewal notice for lease L-1001.", client=FakeGroq(script), model="fake")
assert r["status"] == "completed" and r["steps"] == 3
assert [c["name"] for c in r["tools_called"]] == ["get_lease", "send_notice"]
assert r["input_tokens"] == 300 and r["output_tokens"] == 60
trace = json.load(open(r["trace_path"]))
assert [e["kind"] for e in trace["events"]].count("tool_call") == 2

# emergency cap: an agent that never stops
endless = [reply(calls=[call(str(i), "search_clauses", {"lease_id": "L-1004", "clause_type": "subletting"})]) for i in range(5)]
r2 = run_agent("loop", client=FakeGroq(endless), model="fake", max_iters=5)
assert r2["status"] == "safety_cap" and r2["steps"] == 5

# malformed tool-call JSON must not crash the run
bad = [reply(calls=[NS(id="x", function=NS(name="get_lease", arguments="{not json"))]),
       reply(content="Sorry, retrying.")]
r3 = run_agent("bad", client=FakeGroq(bad), model="fake")
assert r3["status"] == "completed"
print("Agent loop + tracing OK (Groq format)")
