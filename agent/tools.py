"""The 4 tools the agent can call. Each reads/writes SQLite and returns JSON.

Day 0 behaviour is deliberately naive:
  - search_clauses returns a bare "no results" (Project 1 loops on this)
  - send_notice has no idempotency (Project 2 reproduces double-sends, then fixes it)
"""
import json
import os
import pathlib
import sqlite3
from datetime import datetime, timezone

DB_PATH = pathlib.Path(os.environ.get(
    "LEASE_DB", pathlib.Path(__file__).resolve().parents[1] / "db" / "lease_ops.db"))

CLAUSE_TYPES = ["termination", "late_fee", "pet", "subletting", "renewal", "entry"]
NOTICE_TYPES = ["renewal", "rent_increase", "notice_of_entry", "late_rent"]

# Fault injection for Project 2: write the notice, THEN time out.
# The agent sees an error, retries, and the tenant gets two notices.
FAULTS = {"send_notice_timeout_once": False,
          "search_clauses_empty_first": 0}   # Project 1: first N searches return "no results"


def _db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_lease(lease_id: str) -> dict:
    con = _db()
    row = con.execute("SELECT * FROM leases WHERE id = ?", (lease_id,)).fetchone()
    con.close()
    if row is None:
        return {"error": "lease_not_found", "lease_id": lease_id}
    return dict(row)


def search_clauses(lease_id: str, clause_type: str) -> dict:
    if FAULTS["search_clauses_empty_first"] > 0:      # simulated flaky index
        FAULTS["search_clauses_empty_first"] -= 1
        return {"results": [], "message": "no results"}
    con = _db()
    rows = con.execute(
        "SELECT clause_type, text FROM clauses WHERE lease_id = ? AND clause_type = ?",
        (lease_id, clause_type)).fetchall()
    con.close()
    if not rows:
        return {"results": [], "message": "no results"}
    return {"results": [dict(r) for r in rows]}


def send_notice(lease_id: str, notice_type: str) -> dict:
    if notice_type not in NOTICE_TYPES:
        return {"error": "invalid_notice_type", "allowed": NOTICE_TYPES}
    lease = get_lease(lease_id)
    if "error" in lease:
        return lease
    if lease["status"] != "active":
        return {"error": "lease_not_active", "status": lease["status"]}
    if notice_type == "rent_increase" and lease["lease_type"] != "month_to_month":
        return {"error": "rent_increase_not_allowed_on_fixed_lease"}
    con = _db()
    cur = con.execute(
        "INSERT INTO notices (lease_id, notice_type, sent_at) VALUES (?,?,?)",
        (lease_id, notice_type, _now()))
    con.commit()
    notice_id = cur.lastrowid
    con.close()
    if FAULTS["send_notice_timeout_once"]:
        FAULTS["send_notice_timeout_once"] = False
        raise TimeoutError("send_notice timed out")  # notice WAS written
    return {"status": "sent", "notice_id": notice_id,
            "lease_id": lease_id, "notice_type": notice_type}


def create_legal_review_ticket(lease_id: str, reason: str) -> dict:
    con = _db()
    cur = con.execute(
        "INSERT INTO review_tickets (lease_id, reason, created_at) VALUES (?,?,?)",
        (lease_id, reason, _now()))
    con.commit()
    tid = cur.lastrowid
    con.close()
    return {"status": "ticket_created", "ticket_id": tid}


def create_escalation_ticket(lease_id, reason: str, trace_path: str, transcript: str) -> dict:
    """Used by the guards (NOT exposed to the LLM). Carries the trace + conversation."""
    con = _db()
    cur = con.execute(
        "INSERT INTO review_tickets (lease_id, reason, created_at, source, trace_path, transcript) "
        "VALUES (?,?,?,?,?,?)", (lease_id, reason, _now(), "guard", trace_path, transcript))
    con.commit()
    tid = cur.lastrowid
    con.close()
    return {"status": "ticket_created", "ticket_id": tid}


TOOLS = {f.__name__: f for f in
         (get_lease, search_clauses, send_notice, create_legal_review_ticket)}


def call_tool(name: str, args: dict) -> str:
    """Dispatcher the agent loop uses. Always returns a JSON string."""
    if name not in TOOLS:
        return json.dumps({"error": "unknown_tool", "tool": name})
    try:
        return json.dumps(TOOLS[name](**args))
    except TimeoutError as e:
        return json.dumps({"error": "timeout", "detail": str(e)})
    except TypeError as e:
        return json.dumps({"error": "bad_arguments", "detail": str(e)})


# JSON-schema tool definitions (works with most tool-calling LLM APIs)
TOOL_SCHEMAS = [
    {"name": "get_lease",
     "description": "Fetch a lease record by ID (tenant, unit, dates, rent, type, status).",
     "input_schema": {"type": "object",
                      "properties": {"lease_id": {"type": "string"}},
                      "required": ["lease_id"]}},
    {"name": "search_clauses",
     "description": "Find clauses of one type in a lease. Returns the exact clause text.",
     "input_schema": {"type": "object",
                      "properties": {"lease_id": {"type": "string"},
                                     "clause_type": {"type": "string", "enum": CLAUSE_TYPES}},
                      "required": ["lease_id", "clause_type"]}},
    {"name": "send_notice",
     "description": "Send a pre-approved notice template to the tenant of an active lease.",
     "input_schema": {"type": "object",
                      "properties": {"lease_id": {"type": "string"},
                                     "notice_type": {"type": "string", "enum": NOTICE_TYPES}},
                      "required": ["lease_id", "notice_type"]}},
    {"name": "create_legal_review_ticket",
     "description": "Hand off to a lawyer or paralegal. Use for legal questions, conflicting "
                    "clauses, or anything ambiguous. Never give legal advice yourself.",
     "input_schema": {"type": "object",
                      "properties": {"lease_id": {"type": "string"},
                                     "reason": {"type": "string"}},
                      "required": ["lease_id", "reason"]}},
]
