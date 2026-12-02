"""
Run with:  .venv/bin/pytest -q
The first group tests the cleaning rules (no database needed).
The last test runs the full 3-week order story against the real MySQL.
"""
from datetime import date, time
from decimal import Decimal
from pathlib import Path

import pytest

from app.engine import clean, contract, extract, profile

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


# ───── cleaning rules ─────
def test_indian_amounts():
    assert clean.parse_decimal("₹1,23,456.50")[0] == Decimal("123456.50")
    assert clean.parse_decimal("Rs. 2,598")[0] == Decimal("2598.00")
    assert clean.parse_decimal("(1,200.00)")[0] == Decimal("-1200.00")
    assert clean.parse_decimal("abc")[1] is not None


def test_phone_numbers():
    for raw in ["+91 98765 43210", "98765-43210", "09876543210", "919876543210"]:
        assert clean.parse_phone(raw) == ("9876543210", None)
    assert "scientific" in clean.parse_phone("9.87654E+09")[1]
    assert clean.parse_phone("12345")[1] is not None


def test_dates_are_day_first():
    assert clean.parse_date("03/04/2026")[0][0] == date(2026, 4, 3)
    assert clean.parse_date("2026-04-03")[0][0] == date(2026, 4, 3)
    assert clean.parse_date("12-Mar-2026")[0][0] == date(2026, 3, 12)
    assert clean.parse_date("31/02/2026")[1] is not None


def test_times_and_nulls():
    assert clean.parse_time("6:05 PM")[0] == time(18, 5)
    assert clean.parse_time("09:12")[0] == time(9, 12)
    assert clean.is_null(" NA ") and clean.is_null("-") and not clean.is_null("0")


def test_fingerprint_ignores_formatting():
    a = clean.canonical(clean.parse_decimal("₹1,299.00")[0])
    b = clean.canonical(clean.parse_decimal("1299")[0])
    assert a == b


# ───── extract + profile ─────
def test_week1_is_understood():
    e = extract.extract((SAMPLES / "orders_week1.csv").read_bytes())
    assert e.headers[0] == "Order ID" and len(e.rows) == 61
    cols = {c["name"]: c for c in profile.profile(e)}
    assert cols["order_id"]["suggest_key"]
    assert cols["order_date"]["type"] == "date"
    assert cols["mobile_no"]["type"] == "phone"
    assert cols["total_amount"]["type"] == "decimal"
    assert cols["qty"]["type"] == "integer"


def test_renamed_headers_are_matched():
    cols = [{"name": "mobile_no", "source_header": "Mobile No"},
            {"name": "customer_name", "source_header": "Customer Name"},
            {"name": "total_amount", "source_header": "Total Amount"}]
    m = contract.match_headers(cols, ["Phone", "Cust. Name", "Amount (₹)", "Discount"])["mapping"]
    assert m["mobile_no"]["header"] == "Phone"
    assert m["customer_name"]["header"] == "Cust. Name"
    assert m["total_amount"]["header"] == "Amount (₹)"


def test_leading_zeros_are_kept():
    e = extract.extract((SAMPLES / "attendance_march.csv").read_bytes())
    cols = {c["name"]: c for c in profile.profile(e)}
    assert cols["emp_code"]["type"] == "text"
    assert cols["in_time"]["type"] == "time"


# ───── full story against MySQL ─────
def test_three_week_story():
    db = pytest.importorskip("app.db")
    if not db.ping():
        pytest.skip("MySQL is not running")
    from app.engine import runner
    data = (SAMPLES / "orders_week1.csv").read_bytes()
    cols = profile.profile(extract.extract(data))
    spec = [{"name": c["name"], "source_header": c["header"], "aliases": [], "type": c["type"],
             "required": c["suggest_key"], "key": c["suggest_key"], "max_length": c.get("max_length"),
             "scale": c.get("scale"), "formats": c.get("formats") or []} for c in cols]
    pid = runner.create_pipeline("pytest orders", "", spec)
    try:
        def load(name):
            raw = (SAMPLES / name).read_bytes()
            p = runner.get_pipeline(pid)
            chosen = runner.check(p, raw)["chosen"]
            rid = runner.execute_run(pid, runner.save_upload(raw, name), chosen)
            return db.query_one("SELECT * FROM runs WHERE id = %s", (rid,))

        r1 = load("orders_week1.csv")
        assert r1["status"] == "partial" and r1["inserted"] == 58 and r1["quarantined"] == 2
        assert r1["duplicates_in_file"] == 1

        r1b = load("orders_week1.csv")                 # same file again → nothing changes
        assert r1b["inserted"] == 0 and r1b["updated"] == 0 and r1b["unchanged"] == 58

        r2 = load("orders_week2.csv")                  # renamed columns + overlap
        assert r2["updated"] == 6 and r2["inserted"] == 50 and r2["unchanged"] == 9

        r3 = load("orders_week3_messy.csv")            # broken rows quarantined
        assert r3["quarantined"] == 5 and r3["inserted"] == 25

        before = db.query_one(f"SELECT COUNT(*) n FROM inlet_data.`{runner.get_pipeline(pid)['target_table']}`")["n"]
        runner.undo_run(r3["id"])
        after = db.query_one(f"SELECT COUNT(*) n FROM inlet_data.`{runner.get_pipeline(pid)['target_table']}`")["n"]
        assert before - after == 25
    finally:
        runner.delete_pipeline(pid)
