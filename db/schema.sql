CREATE TABLE leases (
  id TEXT PRIMARY KEY,
  tenant TEXT NOT NULL,
  unit TEXT NOT NULL,
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  rent INTEGER NOT NULL,
  lease_type TEXT NOT NULL CHECK (lease_type IN ('fixed','month_to_month')),
  status TEXT NOT NULL CHECK (status IN ('active','expired','terminated'))
);

CREATE TABLE clauses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lease_id TEXT NOT NULL REFERENCES leases(id),
  clause_type TEXT NOT NULL,
  text TEXT NOT NULL
);

-- Day 0: no uniqueness on purpose. Project 2 adds idempotency_key + UNIQUE.
CREATE TABLE notices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lease_id TEXT NOT NULL REFERENCES leases(id),
  notice_type TEXT NOT NULL,
  sent_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'sent'
);

CREATE TABLE review_tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lease_id TEXT,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  source TEXT NOT NULL DEFAULT 'agent',   -- 'agent' (LLM asked) or 'guard' (auto-escalation)
  trace_path TEXT,
  transcript TEXT
);
