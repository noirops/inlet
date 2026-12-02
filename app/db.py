"""db.py — small helpers around PyMySQL. All SQL in Inlet is hand-written."""
import json
import logging
import time
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from .config import DATA_DB, META_DB, MYSQL, BASE_DIR


log = logging.getLogger("inlet.db")


def connect(database=META_DB):
    return pymysql.connect(**MYSQL, database=database, charset="utf8mb4", connect_timeout=10,
                           read_timeout=60, write_timeout=60, autocommit=False, cursorclass=DictCursor)


@contextmanager
def transaction():
    """Everything inside the `with` block commits together, or not at all."""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query(sql, args=None):
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall()
    finally:
        conn.close()


def query_one(sql, args=None):
    rows = query(sql, args)
    return rows[0] if rows else None


def execute(sql, args=None):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.lastrowid


def init_db(retries: int = 5):
    """Create both databases and Inlet's own tables if they don't exist.
    Retries a few times, because a hosted database may still be waking up when the app starts."""
    for attempt in range(1, retries + 1):
        try:
            return _init_db()
        except pymysql.err.OperationalError as exc:
            if attempt == retries:
                raise
            log.warning("Database not ready (%s), retrying in %ss", exc, attempt * 2)
            time.sleep(attempt * 2)


def _init_db():
    conn = pymysql.connect(**MYSQL, charset="utf8mb4", autocommit=True, connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{META_DB}` CHARACTER SET utf8mb4")
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{DATA_DB}` CHARACTER SET utf8mb4")
            cur.execute(f"USE `{META_DB}`")
            schema = (BASE_DIR / "app" / "schema.sql").read_text()
            body = "\n".join(l for l in schema.splitlines() if not l.strip().startswith("--"))
            for statement in body.split(";"):
                if statement.strip():
                    cur.execute(statement)
    finally:
        conn.close()


def ping() -> bool:
    try:
        query("SELECT 1")
        return True
    except Exception:
        return False


def loads(value, default=None):
    if value is None:
        return default
    return json.loads(value) if isinstance(value, (str, bytes)) else value
