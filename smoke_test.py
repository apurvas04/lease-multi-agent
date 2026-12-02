"""Day 0 sanity check. Run: python smoke_test.py"""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from db.seed import build
from agent import tools

build()
c = tools.call_tool
assert "error" not in json.loads(c("get_lease", {"lease_id": "L-1001"}))
assert json.loads(c("get_lease", {"lease_id": "L-9999"}))["error"] == "lease_not_found"
assert len(json.loads(c("search_clauses", {"lease_id": "L-1005", "clause_type": "termination"}))["results"]) == 2
assert json.loads(c("search_clauses", {"lease_id": "L-1004", "clause_type": "subletting"}))["results"] == []
assert json.loads(c("send_notice", {"lease_id": "L-1003", "notice_type": "late_rent"}))["error"] == "lease_not_active"
assert json.loads(c("send_notice", {"lease_id": "L-1001", "notice_type": "rent_increase"}))["error"].startswith("rent_increase")
assert json.loads(c("send_notice", {"lease_id": "L-1001", "notice_type": "renewal"}))["status"] == "sent"

# Reproduce the Project 2 bug: timeout AFTER write, agent retries, duplicate row
tools.FAULTS["send_notice_timeout_once"] = True
assert json.loads(c("send_notice", {"lease_id": "L-1002", "notice_type": "late_rent"}))["error"] == "timeout"
c("send_notice", {"lease_id": "L-1002", "notice_type": "late_rent"})
import sqlite3
n = sqlite3.connect(tools.DB_PATH).execute(
    "SELECT COUNT(*) FROM notices WHERE lease_id='L-1002' AND notice_type='late_rent'").fetchone()[0]
print("duplicate late_rent notices for L-1002:", n)
assert n == 2
print("All Day 0 checks passed.")

# Project 1 fault: first N searches return "no results" even when the clause exists
tools.FAULTS["search_clauses_empty_first"] = 2
args = {"lease_id": "L-1001", "clause_type": "late_fee"}
assert json.loads(c("search_clauses", args))["results"] == []
assert json.loads(c("search_clauses", args))["results"] == []
assert len(json.loads(c("search_clauses", args))["results"]) == 1
print("Flaky-search fault OK.")
