"""
reset_demo.py — wipe all pipelines, runs and loaded data so the demo starts fresh.

    .venv/bin/python scripts/reset_demo.py

Drops the inlet_meta and inlet_data databases, recreates them empty,
and clears data/uploads and data/inbox. Asks for confirmation first.
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql  # noqa: E402

from app import db  # noqa: E402
from app.config import DATA_DB, INBOX_DIR, META_DB, MYSQL, UPLOAD_DIR  # noqa: E402

if "--yes" not in sys.argv:
    answer = input(f"This deletes every pipeline and all data in `{META_DB}` and `{DATA_DB}`. Type 'reset' to continue: ")
    if answer.strip() != "reset":
        print("Cancelled.")
        sys.exit(0)

conn = pymysql.connect(**MYSQL, autocommit=True)
with conn.cursor() as cur:
    cur.execute(f"DROP DATABASE IF EXISTS `{DATA_DB}`")
    cur.execute(f"DROP DATABASE IF EXISTS `{META_DB}`")
conn.close()
for folder in (UPLOAD_DIR, INBOX_DIR):
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
db.init_db()
print("Done. Inlet is empty and ready for a fresh demo. Restart the server if it is running.")
