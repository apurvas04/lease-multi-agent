"""Day 0 agent (Groq version): plain Python loop, LLM picks tools, sees results, replies.

Deliberately has NO loop detection or cost budget. Those are Project 1.
The only guard is a high emergency cap so a bug can't burn your quota.
"""
import json
import os
import time

from agent.tools import TOOL_SCHEMAS, call_tool
from agent.trace import Tracer

# Check https://console.groq.com/docs/models for current model names; override with AGENT_MODEL
DEFAULT_MODEL = "openai/gpt-oss-20b"
EMERGENCY_CAP = 30
RATE_LIMIT_RETRIES = 5

# tools.py keeps one neutral schema; convert it to the OpenAI-style format Groq expects
GROQ_TOOLS = [{"type": "function",
               "function": {"name": t["name"], "description": t["description"],
                            "parameters": t["input_schema"]}} for t in TOOL_SCHEMAS]

SYSTEM_PROMPT = """You are a lease operations assistant for a property company's legal team.
You help property managers and leasing agents with lease questions and tenant notices.

Rules:
- Lease IDs look like L-1001. If a user writes a malformed ID such as L1001, normalise it.
- When asked about a clause, quote the clause text exactly. Do not paraphrase it into advice.
- Before sending any notice, confirm the lease with get_lease.
- Only send a notice when the user asks for one, and only with a notice type you were given.
- You do NOT give legal advice or opinions. For legal questions, conflicting clauses or anything
  ambiguous, create a legal review ticket and tell the user someone will follow up.
- If required information is missing (lease ID or notice type), ask the user instead of guessing.
- Be brief.
"""


def _chat(client, model, messages, tracer):
    """One LLM call. Retries only on rate limits (HTTP 429); these are not agent loops."""
    for attempt in range(RATE_LIMIT_RETRIES):
        try:
            return client.chat.completions.create(
                model=model, messages=messages, tools=GROQ_TOOLS,
                tool_choice="auto", max_completion_tokens=2048)
        except Exception as e:                      # noqa: BLE001
            if type(e).__name__ == "RateLimitError" and attempt < RATE_LIMIT_RETRIES - 1:
                wait = 5 * (attempt + 1)
                tracer.log("rate_limited", attempt=attempt, wait_s=wait)
                time.sleep(wait)
                continue
            raise


def run_agent(user_message, client=None, model=None, max_iters=EMERGENCY_CAP, tracer=None):
    if client is None:
        from groq import Groq
        client = Groq()                             # reads GROQ_API_KEY
    model = model or os.environ.get("AGENT_MODEL", DEFAULT_MODEL)
    tracer = tracer or Tracer(user_message)

    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message}]
    tools_called, in_tok, out_tok = [], 0, 0
    answer, status, step = "", "safety_cap", 0

    for step in range(max_iters):
        try:
            resp = _chat(client, model, messages, tracer)
        except Exception as e:                      # noqa: BLE001
            answer, status = f"LLM error: {type(e).__name__}", "llm_error"
            tracer.log("llm_error", error=str(e)[:500])
            break
        msg = resp.choices[0].message
        in_tok += resp.usage.prompt_tokens
        out_tok += resp.usage.completion_tokens
        tracer.log("llm_call", step=step, model=model,
                   finish_reason=resp.choices[0].finish_reason,
                   input_tokens=resp.usage.prompt_tokens,
                   output_tokens=resp.usage.completion_tokens)

        calls = msg.tool_calls or []
        assistant = {"role": "assistant", "content": msg.content or ""}
        if calls:
            assistant["tool_calls"] = [
                {"id": c.id, "type": "function",
                 "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in calls]
        messages.append(assistant)

        if not calls:
            answer, status = msg.content or "", "completed"
            tracer.log("final", answer=answer)
            break

        for c in calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            out = (call_tool(c.function.name, args) if isinstance(args, dict)
                   else json.dumps({"error": "bad_arguments", "detail": "arguments were not valid JSON"}))
            tools_called.append({"name": c.function.name, "arguments": args})
            tracer.log("tool_call", name=c.function.name, arguments=args, result=out)
            messages.append({"role": "tool", "tool_call_id": c.id, "content": out})
    else:
        answer = "Stopped: emergency step cap reached."
        tracer.log("safety_cap", steps=max_iters)

    return {"answer": answer, "status": status, "tools_called": tools_called,
            "steps": step + 1, "input_tokens": in_tok, "output_tokens": out_tok,
            "trace_path": tracer.save()}
