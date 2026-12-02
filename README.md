# Lease Ops Agent: 3 production skills for AI agents

A small agent that helps property managers and leasing agents with lease questions and
tenant notices, so the legal team stops answering the same questions. It never gives legal
advice: it quotes clauses, sends pre-approved notice templates, and escalates anything
ambiguous to a lawyer.

**Who it is for**
- End users: property managers and leasing agents (internal)
- Business users: in-house counsel, paralegals, compliance officer, head of legal ops

## Quick start
```bash
python db/seed.py          # create the SQLite DB (20 fake leases)
python smoke_test.py       # verify tools + reproduce the duplicate-notice bug
```

## Tools
`get_lease` · `search_clauses` · `send_notice` · `create_legal_review_ticket`

## Projects (results tables get filled in as you build)
| Project | Problem | Fix | Before | After |
|---|---|---|---|---|
| 1. Loop + budget guard | Agent loops on missing clauses | Step limit, cost budget, repeat detection, human escalation | stuck rate: _ | _ |
| 2. Trajectory eval + idempotency | Retry sends duplicate legal notices | Idempotency key `notice:{lease_id}:{notice_type}:{request_id}` | duplicates: _ | _ |
| 3. Single vs multi-agent | Is multi-agent worth the cost? | Benchmark on 20-30 harder tasks | _ | _ |

## Design rules
- No legal advice. Legal questions and conflicting clauses go to `create_legal_review_ticket`.
- Writes (`send_notice`) must be safe to retry.
