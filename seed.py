"""Create lease_ops.db with 20 fake leases. Deterministic: same data every run."""
import pathlib
import random
import sqlite3
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parent
DB_PATH = ROOT / "lease_ops.db"

TEMPLATES = {
    "termination": "Either party may terminate this lease with {n} days' written notice.",
    "late_fee": "Rent unpaid after the 5th of the month incurs a late fee of {n}.",
    "pet": "Pets are allowed only with written landlord approval and a deposit of {n}.",
    "subletting": "Subletting requires prior written consent of the landlord.",
    "renewal": "This lease may be renewed for 12 months by mutual written agreement, with {n} days' notice.",
    "entry": "Landlord may enter the unit with {n} hours' notice for repairs or inspection.",
}
VALUES = {"termination": [30, 60, 90], "late_fee": [500, 750, 1000],
          "pet": [5000, 10000], "subletting": [0], "renewal": [30, 45, 60], "entry": [24, 48]}

NAMES = ["Rohan Mehta", "Ananya Iyer", "Vikram Singh", "Divya Reddy", "Farhan Ali",
         "Neha Kulkarni", "Suresh Babu", "Isha Verma", "Manoj Pillai", "Lakshmi Menon",
         "Aditya Joshi", "Pooja Hegde", "Imran Sheikh", "Kavya Rao", "Rahul Desai"]


def clause(kind, n=None):
    n = n if n is not None else VALUES[kind][0]
    return (kind, TEMPLATES[kind].format(n=n))


def build():
    rng = random.Random(42)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.executescript((ROOT / "schema.sql").read_text())

    leases, clauses = [], {}
    # Hand-written leases the test set depends on
    leases += [
        ("L-1001", "Priya Nair", "A-101", "2026-01-01", "2026-12-31", 18000, "fixed", "active"),
        ("L-1002", "Arjun Rao", "A-102", "2025-06-01", "2026-05-31", 22000, "month_to_month", "active"),
        ("L-1003", "Meera Shah", "B-201", "2024-01-01", "2025-01-01", 20000, "fixed", "expired"),
        ("L-1004", "Kiran Gowda", "B-202", "2026-02-01", "2027-01-31", 16000, "fixed", "active"),
        ("L-1005", "Sana Khan", "C-301", "2026-03-01", "2027-02-28", 25000, "fixed", "active"),
    ]
    full = ["termination", "late_fee", "pet", "subletting", "renewal", "entry"]
    clauses["L-1001"] = [clause(k) for k in full]
    clauses["L-1002"] = [clause(k) for k in full]
    clauses["L-1003"] = [clause(k) for k in full]
    # L-1004: no subletting and no pet clause (missing-clause cases)
    clauses["L-1004"] = [clause(k) for k in full if k not in ("subletting", "pet")]
    # L-1005: two conflicting termination clauses (conflict case)
    clauses["L-1005"] = [clause("termination", 30), clause("termination", 60)] + \
                        [clause(k) for k in ("late_fee", "renewal", "entry")]

    # 15 generated leases
    for i in range(6, 21):
        lid = f"L-{1000 + i}"
        start = date(2026, 1, 1) + timedelta(days=rng.randint(0, 200))
        leases.append((lid, NAMES[i - 6], f"{rng.choice('ABCD')}-{rng.randint(101, 420)}",
                       start.isoformat(), (start + timedelta(days=365)).isoformat(),
                       rng.choice([14000, 17000, 19500, 23000, 28000]), "fixed", "active"))
        kinds = [k for k in full if k != "subletting" or i % 2 == 0]
        clauses[lid] = [clause(k, rng.choice(VALUES[k])) for k in kinds]

    con.executemany("INSERT INTO leases VALUES (?,?,?,?,?,?,?,?)", leases)
    for lid, rows in clauses.items():
        con.executemany("INSERT INTO clauses (lease_id, clause_type, text) VALUES (?,?,?)",
                        [(lid, k, t) for k, t in rows])
    con.commit()
    con.close()
    print(f"Seeded {len(leases)} leases -> {DB_PATH}")


if __name__ == "__main__":
    build()
