"""Builds the demo story in separate databases (deck_meta / deck_data) for the deck screenshots.

    source deck/tools/deckenv.sh && .venv/bin/python deck/tools/story.py part1   # week 1 + attendance
    source deck/tools/deckenv.sh && .venv/bin/python deck/tools/story.py part2   # week 2 (inbox) + week 3
"""
import json
import shutil
import sys
from pathlib import Path

import pymysql

from app.config import DATA_DB, INBOX_DIR, META_DB, MYSQL

assert META_DB == "deck_meta" and DATA_DB == "deck_data", "run with deck/tools/deckenv.sh"
from app import db  # noqa: E402
from app.engine import extract, profile, runner  # noqa: E402

S = Path("samples")
STATE = Path("deck/_build/state.json")


def spec_for(name, keys):
    cols = profile.profile(extract.extract((S / name).read_bytes()))
    return [{"name": c["name"], "source_header": c["header"], "aliases": [], "type": c["type"],
             "required": c["name"] in keys, "key": c["name"] in keys, "max_length": c.get("max_length"),
             "scale": c.get("scale"), "formats": c.get("formats") or []} for c in cols]


def load(pid, name):
    raw = (S / name).read_bytes()
    p = runner.get_pipeline(pid)
    return runner.execute_run(pid, runner.save_upload(raw, name), runner.check(p, raw)["chosen"])


if sys.argv[1] == "part1":
    conn = pymysql.connect(**MYSQL, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS deck_meta")
        cur.execute("DROP DATABASE IF EXISTS deck_data")
    conn.close()
    shutil.rmtree("deck/_build/data", ignore_errors=True)
    (Path("deck/_build/data/uploads")).mkdir(parents=True, exist_ok=True)
    db.init_db()
    orders = runner.create_pipeline("Weekly orders", "Every Monday from the seller portal", spec_for("orders_week1.csv", {"order_id"}))
    att = runner.create_pipeline("Biometric attendance", "Daily punches from the eSSL machine", spec_for("attendance_march.csv", {"emp_code", "date"}))
    r1 = load(orders, "orders_week1.csv")
    load(att, "attendance_march.csv")
    week2 = runner.save_upload((S / "orders_week2.csv").read_bytes(), "orders_week2.csv")
    week1 = runner.save_upload((S / "orders_week1.csv").read_bytes(), "orders_week1.csv")
    STATE.write_text(json.dumps({"orders": orders, "att": att, "run1": r1, "week2_token": week2, "week1_token": week1}))
    print(STATE.read_text())
else:
    st = json.loads(STATE.read_text())
    p = runner.get_pipeline(st["orders"])
    inbox = INBOX_DIR / p["slug"]
    inbox.mkdir(parents=True, exist_ok=True)
    f = inbox / "orders_week2.csv"
    f.write_bytes((S / "orders_week2.csv").read_bytes())
    print("inbox:", runner.process_inbox_file(p, f))         # week 2 arrives through the folder
    st["run3"] = load(st["orders"], "orders_week3_messy.csv")
    STATE.write_text(json.dumps(st))
    print(db.query("SELECT id, file_name, trigger_type, status, inserted, updated, unchanged, quarantined FROM runs ORDER BY id"))
