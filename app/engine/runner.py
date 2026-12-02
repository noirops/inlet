"""
runner.py — runs a file through a pipeline: Extract → Match → Transform →
Validate → Stage → Merge → Record.  Also creates pipelines and undoes runs.

The important guarantees:
  * Idempotent: loading the same data twice changes nothing the second time,
    because every row has a fingerprint (_row_key) with a UNIQUE index.
  * All-or-nothing: the merge into the real table happens in ONE transaction.
  * Partial success: bad rows go to quarantine, good rows still load.
  * Reversible: rows a run overwrites are copied to <table>__history first.
"""
import hashlib
import json
import re
import uuid
from collections import Counter
from datetime import datetime

from .. import db
from ..config import INBOX_DIR, UPLOAD_DIR
from . import clean, sqlgen
from . import contract as ct
from . import extract as ex
from .profile import pretty_format
from .sqlgen import q, table_ref

CHUNK = 1000


# ───────────────────────── uploads ─────────────────────────
def save_upload(data: bytes, filename: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "file.csv")[-80:]
    token = f"{uuid.uuid4().hex[:12]}__{safe}"
    (UPLOAD_DIR / token).write_bytes(data)
    return token


def read_upload(token: str):
    if not re.fullmatch(r"[a-f0-9]{12}__[A-Za-z0-9._-]+", token or ""):
        raise ValueError("Unknown upload")
    path = UPLOAD_DIR / token
    if not path.exists():
        raise FileNotFoundError("This upload has expired. Please upload the file again.")
    return path.read_bytes(), token.split("__", 1)[1]


def sha256(data) -> str:
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


# ───────────────────────── pipelines ─────────────────────────
def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "pipeline"
    return ("p_" + s) if s[0].isdigit() else s


def get_pipeline(pipeline_id: int):
    p = db.query_one(
        "SELECT p.*, s.total_runs, s.rows_inserted, s.rows_updated, s.rows_quarantined, s.last_run_at "
        "FROM pipelines p JOIN pipeline_stats s ON s.pipeline_id = p.id WHERE p.id = %s", (pipeline_id,))
    if not p:
        return None
    c = db.query_one("SELECT spec FROM contracts WHERE pipeline_id = %s AND version = %s",
                     (pipeline_id, p["current_version"]))
    p["contract"] = db.loads(c["spec"])
    p["inbox"] = str(INBOX_DIR / p["slug"])
    return p


def list_pipelines():
    rows = db.query(
        "SELECT p.*, s.total_runs, s.rows_inserted, s.rows_updated, s.rows_quarantined, s.last_run_at, "
        "  (SELECT status FROM runs r WHERE r.pipeline_id = p.id ORDER BY r.id DESC LIMIT 1) AS last_status "
        "FROM pipelines p JOIN pipeline_stats s ON s.pipeline_id = p.id ORDER BY p.created_at DESC")
    for p in rows:
        p["inbox"] = str(INBOX_DIR / p["slug"])
    return rows


def create_pipeline(name: str, description: str, columns: list) -> int:
    slug = base = slugify(name)
    n = 2
    while db.query_one("SELECT id FROM pipelines WHERE slug = %s OR target_table = %s", (slug, slug)):
        slug = f"{base}_{n}"
        n += 1
    for c in columns:
        if c.get("key"):
            c["required"] = True                     # a key must always be present
        sqlgen.q(c["name"])                          # validates every column name
    contract = {"columns": columns}
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sqlgen.create_table_sql(slug, columns, name))
            cur.execute(sqlgen.create_history_sql(slug, columns))
            cur.execute("INSERT INTO pipelines (name, slug, description, target_table) VALUES (%s,%s,%s,%s)",
                        (name, slug, description, slug))
            pid = cur.lastrowid
            cur.execute("INSERT INTO contracts (pipeline_id, version, spec, change_note) VALUES (%s, 1, %s, %s)",
                        (pid, json.dumps(contract), "Created from sample file"))
        conn.commit()
    except Exception:
        conn.rollback()
        with conn.cursor() as cur:                   # CREATE TABLE can't be rolled back, so clean up
            cur.execute(f"DROP TABLE IF EXISTS {table_ref(slug)}, {table_ref(slug, '__history')}")
        raise
    finally:
        conn.close()
    (INBOX_DIR / slug).mkdir(parents=True, exist_ok=True)
    return pid


def save_contract_version(pipeline_id: int, contract: dict, note: str) -> int:
    with db.transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_version FROM pipelines WHERE id = %s FOR UPDATE", (pipeline_id,))
            version = cur.fetchone()["current_version"] + 1
            cur.execute("INSERT INTO contracts (pipeline_id, version, spec, change_note) VALUES (%s,%s,%s,%s)",
                        (pipeline_id, version, json.dumps(contract), note[:500]))
            cur.execute("UPDATE pipelines SET current_version = %s WHERE id = %s", (version, pipeline_id))
    return version


def delete_pipeline(pipeline_id: int):
    p = get_pipeline(pipeline_id)
    if not p:
        return
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {table_ref(p['target_table'])}, {table_ref(p['target_table'], '__history')}")
            cur.execute("DELETE FROM pipelines WHERE id = %s", (pipeline_id,))
        conn.commit()
    finally:
        conn.close()


# ───────────────────────── transform + validate ─────────────────────────
def transform(contract: dict, extracted, chosen: dict, filename: str, run_id: int):
    """Clean and validate every row. Returns good records (ready for SQL),
    bad rows (for quarantine) and statistics."""
    columns = contract["columns"]
    keys = ct.key_columns(contract) or [c["name"] for c in columns]
    index = {h: i for i, h in enumerate(extracted.headers)}
    width = len(extracted.headers)
    now = datetime.now().replace(microsecond=0)
    good, bad, dup = {}, [], 0
    formats = {c["name"]: Counter() for c in columns}
    for line, cells in extracted.rows:
        errors, values = [], {}
        if len(cells) > width and any(cells[width:]):
            errors.append("the row has more values than the file has columns")
        for col in columns:
            i = index.get(chosen.get(col["name"]))
            raw = cells[i] if i is not None and i < len(cells) else ""
            if clean.is_null(raw):
                values[col["name"]] = None
                if col.get("required"):
                    errors.append(f"{col['name']}: value is missing")
                continue
            value, err, fmt = clean.parse_value(raw, col)
            if err:
                errors.append(f"{col['name']}: {err}")
            values[col["name"]] = value
            if fmt:
                formats[col["name"]][fmt] += 1
        if errors:
            raw_row = {h: (cells[i] if i < len(cells) else "") for i, h in enumerate(extracted.headers)}
            bad.append((line, raw_row, errors))
            continue
        row_key = sha256("|".join(clean.canonical(values[k]) for k in keys))
        row_hash = sha256("|".join(clean.canonical(values[c["name"]]) for c in columns))
        if row_key in good:
            dup += 1                                   # same key twice in one file: last one wins
        good[row_key] = tuple(values[c["name"]] for c in columns) + (
            row_key, row_hash, run_id, filename[:255], line, now)
    return {"good": list(good.values()), "bad": bad, "duplicates_in_file": dup, "formats": formats}


def format_notes(contract, formats) -> list:
    notes = []
    for col in contract["columns"]:
        if col["type"] in ("date", "datetime") and formats.get(col["name"]):
            new = [f for f in formats[col["name"]] if f not in (col.get("formats") or [])]
            if new:
                count = sum(formats[col["name"]][f] for f in new)
                notes.append(f"New date format {', '.join(pretty_format(f) for f in new)} in {col['name']}")
    return notes


# ───────────────────────── check (no writes) ─────────────────────────
def duplicate_run(pipeline_id: int, file_hash: str):
    return db.query_one("SELECT id, started_at FROM runs WHERE pipeline_id = %s AND file_sha256 = %s "
                        "AND status IN ('success','partial') ORDER BY id DESC LIMIT 1", (pipeline_id, file_hash))


def check(pipeline: dict, data: bytes, chosen: dict = None):
    """Compare a new file with the pipeline's contract and dry-run the load."""
    contract = pipeline["contract"]
    extracted = ex.extract(data)
    match = ct.match_headers(contract["columns"], extracted.headers)
    if chosen is None:
        chosen = {name: (m["header"] if m else None) for name, m in match["mapping"].items()}
    missing_required = [c["name"] for c in contract["columns"] if c.get("required") and not chosen.get(c["name"])]
    t = transform(contract, extracted, chosen, "preview", 0)
    new = changed = unchanged = 0
    if t["good"]:
        existing = {}
        keys = [rec[-6] for rec in t["good"]]
        for i in range(0, len(keys), CHUNK):
            part = keys[i:i + CHUNK]
            rows = db.query(f"SELECT `_row_key`, `_row_hash` FROM {table_ref(pipeline['target_table'])} "
                            f"WHERE `_row_key` IN ({', '.join(['%s'] * len(part))})", part)
            existing.update({r["_row_key"]: r["_row_hash"] for r in rows})
        for rec in t["good"]:
            if rec[-6] not in existing:
                new += 1
            elif existing[rec[-6]] != rec[-5]:
                changed += 1
            else:
                unchanged += 1
    return {
        "extracted": extracted, "match": match, "chosen": chosen,
        "missing_required": missing_required,
        "missing_optional": [c["name"] for c in contract["columns"] if not c.get("required") and not chosen.get(c["name"])],
        "valid": len(t["good"]), "invalid": len(t["bad"]), "bad_examples": t["bad"][:8],
        "duplicates_in_file": t["duplicates_in_file"],
        "new": new, "changed": changed, "unchanged": unchanged,
        "format_notes": format_notes(contract, t["formats"]),
        "duplicate_of": duplicate_run(pipeline["id"], sha256(data)),
    }


# ───────────────────────── execute ─────────────────────────
def execute_run(pipeline_id: int, token: str, chosen: dict, trigger: str = "upload") -> int:
    data, filename = read_upload(token)
    pipeline = get_pipeline(pipeline_id)
    contract = pipeline["contract"]
    table = pipeline["target_table"]
    columns = contract["columns"]

    version = pipeline["current_version"]
    learned = ct.learn_aliases(contract, chosen)
    if learned:
        version = save_contract_version(pipeline_id, contract, "Learned new header names: " + "; ".join(learned))

    run_id = db.execute(
        "INSERT INTO runs (pipeline_id, contract_version, file_name, file_sha256, upload_token, trigger_type, status) "
        "VALUES (%s,%s,%s,%s,%s,%s,'running')",
        (pipeline_id, version, filename, sha256(data), token, trigger))
    try:
        extracted = ex.extract(data)
        t = transform(contract, extracted, chosen, filename, run_id)
        notes = list(extracted.notes)
        notes += [f"Learned: {n}" for n in learned]
        notes += format_notes(contract, t["formats"])
        ignored = [h for h in extracted.headers if h not in chosen.values()]
        if ignored:
            notes.append(f"Ignored new column: {', '.join(ignored)}")
        if t["duplicates_in_file"]:
            notes.append(f"Merged {t['duplicates_in_file']} repeated row{'s' if t['duplicates_in_file'] > 1 else ''}")

        staging = f"_stg_run_{run_id}"
        steps = [
            ("Create a temporary staging table shaped like the target",
             f"CREATE TEMPORARY TABLE {q(staging)} LIKE {table_ref(table)}"),
            (f"Bulk-insert {len(t['good'])} valid row(s) into staging, {CHUNK} at a time",
             sqlgen.insert_staging_sql(staging, columns)),
            ("Copy the current version of rows that are about to change (for undo)",
             sqlgen.save_history_sql(table, staging, columns)),
            ("Update rows whose key exists but whose values changed",
             sqlgen.update_changed_sql(table, staging, columns)),
            ("Insert rows whose key is new", sqlgen.insert_new_sql(table, staging, columns)),
            ("Remove the staging table", f"DROP TEMPORARY TABLE {q(staging)}"),
        ]
        conn = db.connect()
        try:
            with conn.cursor() as cur:
                cur.execute(steps[0][1])
                for i in range(0, len(t["good"]), CHUNK):
                    cur.executemany(steps[1][1], t["good"][i:i + CHUNK])
                cur.execute(steps[2][1], (run_id,))
                cur.execute(steps[3][1])
                updated = cur.rowcount
                cur.execute(steps[4][1])
                inserted = cur.rowcount
                cur.execute(steps[5][1])
                if t["bad"]:
                    cur.executemany(
                        "INSERT INTO quarantine (run_id, source_line, raw_row, errors) VALUES (%s,%s,%s,%s)",
                        # stored as [[header, value], ...] because MySQL JSON objects don't keep key order
                        [(run_id, line, json.dumps(list(raw.items()), ensure_ascii=False),
                          json.dumps(errs, ensure_ascii=False))
                         for line, raw, errs in t["bad"]])
                unchanged = len(t["good"]) - inserted - updated
                bad = len(t["bad"])
                if not extracted.rows:
                    status, message = "failed", "The file has no data rows."
                elif not t["good"]:
                    status, message = "failed", f"No valid rows — all {bad} row(s) were quarantined."
                elif bad:
                    status, message = "partial", f"Loaded the valid rows. {bad} row(s) need fixing."
                else:
                    status, message = "success", "Every row passed validation and was loaded."
                cur.execute(
                    "UPDATE runs SET status=%s, message=%s, rows_read=%s, inserted=%s, updated=%s, unchanged=%s, "
                    "duplicates_in_file=%s, quarantined=%s, notes=%s, sql_log=%s, finished_at=NOW() WHERE id=%s",
                    (status, message, len(extracted.rows), inserted, updated, unchanged,
                     t["duplicates_in_file"], bad, json.dumps(notes, ensure_ascii=False),
                     json.dumps(steps), run_id))
            conn.commit()                              # ← the whole load becomes visible at once
        except Exception:
            conn.rollback()                            # ← or nothing changes at all
            raise
        finally:
            conn.close()
    except Exception as exc:
        db.execute("UPDATE runs SET status='failed', message=%s, finished_at=NOW() WHERE id=%s",
                   (f"The load was rolled back, nothing changed. Reason: {exc}", run_id))
    return run_id


# ───────────────────────── undo ─────────────────────────
def latest_undoable(pipeline_id: int):
    r = db.query_one("SELECT id FROM runs WHERE pipeline_id = %s AND status IN ('success','partial') "
                     "ORDER BY id DESC LIMIT 1", (pipeline_id,))
    return r["id"] if r else None


def undo_run(run_id: int) -> str:
    run = db.query_one("SELECT * FROM runs WHERE id = %s", (run_id,))
    if not run or latest_undoable(run["pipeline_id"]) != run_id:
        return "Only the most recent successful run can be undone (like Ctrl+Z, newest first)."
    pipeline = get_pipeline(run["pipeline_id"])
    delete_sql, restore_sql, clear_sql = sqlgen.undo_sql(pipeline["target_table"], pipeline["contract"]["columns"])
    with db.transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(delete_sql, (run_id,))
            removed = cur.rowcount
            cur.execute(restore_sql, (run_id,))
            restored = cur.rowcount
            cur.execute(clear_sql, (run_id,))
            cur.execute("UPDATE runs SET status='undone', message=%s WHERE id=%s",
                        (f"Undone: removed {removed} row(s) and restored {restored} earlier version(s).", run_id))
    return f"Run #{run_id} undone — removed {removed} row(s), restored {restored} earlier version(s)."


# ───────────────────────── inbox automation ─────────────────────────
def record_simple_run(pipeline_id, filename, data, token, status, message, notes=None):
    return db.execute(
        "INSERT INTO runs (pipeline_id, file_name, file_sha256, upload_token, trigger_type, status, message, notes, finished_at) "
        "VALUES (%s,%s,%s,%s,'inbox',%s,%s,%s,NOW())",
        (pipeline_id, filename, sha256(data), token, status, message, json.dumps(notes or [])))


def process_inbox_file(pipeline: dict, path) -> str:
    """Called by the folder watcher. Returns where the file should move: processed / needs_review / skipped."""
    data = path.read_bytes()
    token = save_upload(data, path.name)
    dup = duplicate_run(pipeline["id"], sha256(data))
    if dup:
        record_simple_run(pipeline["id"], path.name, data, token, "skipped",
                          f"This exact file was already loaded in run #{dup['id']}, so it was skipped.")
        return "skipped"
    extracted = ex.extract(data)
    match = ct.match_headers(pipeline["contract"]["columns"], extracted.headers)
    chosen = {name: m["header"] for name, m in match["mapping"].items() if m and m["score"] >= ct.AUTO_ACCEPT}
    missing = [c["name"] for c in pipeline["contract"]["columns"] if c.get("required") and not chosen.get(c["name"])]
    if missing:
        record_simple_run(pipeline["id"], path.name, data, token, "blocked",
                          "Needs your review: couldn't confidently find required column(s) " + ", ".join(missing) + ".")
        return "needs_review"
    execute_run(pipeline["id"], token, chosen, trigger="inbox")
    return "processed"
