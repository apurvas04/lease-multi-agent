"""Lease-ops agent (Groq): plain Python loop, LLM picks tools, sees results, replies.

guards=None            -> Day 0 behaviour (only a high emergency cap)   = "before"
guards=GuardConfig()   -> step limit + cost budget + repeat detection + human escalation = "after"
"""
import json
import os
import re
import time

from agent.guards import Guard, GuardConfig
from agent.tools import TOOL_SCHEMAS, call_tool, create_escalation_ticket
from agent.trace import Tracer

# Check https://console.groq.com/docs/models for current model names; override with AGENT_MODEL
DEFAULT_MODEL = "openai/gpt-oss-20b"
EMERGENCY_CAP = 30
RATE_LIMIT_RETRIES = 5

FALLBACK = ("I wasn't able to complete this request automatically. I've passed it to our legal "
            "operations team (ticket #{ticket}) with the full conversation, and someone will "
            "follow up with you.")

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


def _guess_lease_id(user_message, tools_called):
    for c in reversed(tools_called):
        if isinstance(c.get("arguments"), dict) and c["arguments"].get("lease_id"):
            return c["arguments"]["lease_id"]
    m = re.search(r"L-?\s?(\d{4})", user_message)
    return f"L-{m.group(1)}" if m else None


def _escalate(trip, messages, user_message, tools_called, tracer):
    code, detail = trip
    transcript = json.dumps([m for m in messages if m["role"] != "system"], default=str)[:20000]
    ticket = create_escalation_ticket(
        _guess_lease_id(user_message, tools_called),
        f"[auto-escalation: {code}] {detail}", tracer.path(), transcript)
    tracer.log("escalated", code=code, detail=detail, ticket_id=ticket["ticket_id"])
    return FALLBACK.format(ticket=ticket["ticket_id"]), f"escalated_{code}"


def run_agent(user_message, client=None, model=None, max_iters=EMERGENCY_CAP,
              tracer=None, guards: GuardConfig | None = None):
    if client is None:
        from groq import Groq
        client = Groq()                             # reads GROQ_API_KEY
    model = model or os.environ.get("AGENT_MODEL", DEFAULT_MODEL)
    tracer = tracer or Tracer(user_message)
    guard = Guard(guards) if guards else None

    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message}]
    tools_called, in_tok, out_tok, llm_calls = [], 0, 0, 0
    answer, status = "Stopped: emergency step cap reached.", "safety_cap"

    for _ in range(max_iters):
        if guard and (trip := guard.before_llm_call(llm_calls, in_tok, out_tok)):
            answer, status = _escalate(trip, messages, user_message, tools_called, tracer)
            break
        try:
            resp = _chat(client, model, messages, tracer)
        except Exception as e:                      # noqa: BLE001
            answer, status = f"LLM error: {type(e).__name__}", "llm_error"
            tracer.log("llm_error", error=str(e)[:500])
            break
        llm_calls += 1
        msg = resp.choices[0].message
        in_tok += resp.usage.prompt_tokens
        out_tok += resp.usage.completion_tokens
        tracer.log("llm_call", step=llm_calls - 1, model=model,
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

        tripped = None
        for c in calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            if guard and (tripped := guard.before_tool_call(c.function.name, args)):
                break                               # repeated call: do NOT execute it
            out = (call_tool(c.function.name, args) if isinstance(args, dict)
                   else json.dumps({"error": "bad_arguments", "detail": "arguments were not valid JSON"}))
            tools_called.append({"name": c.function.name, "arguments": args})
            tracer.log("tool_call", name=c.function.name, arguments=args, result=out)
            messages.append({"role": "tool", "tool_call_id": c.id, "content": out})
        if tripped:
            answer, status = _escalate(tripped, messages, user_message, tools_called, tracer)
            break
    else:
        tracer.log("safety_cap", steps=max_iters)

    return {"answer": answer, "status": status, "tools_called": tools_called,
            "steps": llm_calls, "input_tokens": in_tok, "output_tokens": out_tok,
            "trace_path": tracer.save()}
