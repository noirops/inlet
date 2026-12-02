"""
sqlgen.py — writes the SQL that Inlet runs.

Values are always sent as %s parameters (never pasted into SQL text), which
prevents SQL injection. Table and column NAMES cannot be parameters in MySQL,
so q() only accepts names made of a-z, 0-9 and _ and wraps them in backticks.
"""
import re

from ..config import DATA_DB
SYSTEM_COLUMNS = ["_row_key", "_row_hash", "_run_id", "_source_file", "_source_line", "_loaded_at"]

MYSQL_TYPES = {
    "integer": "BIGINT",
    "date": "DATE",
    "datetime": "DATETIME",
    "time": "TIME",
    "boolean": "TINYINT(1)",
    "email": "VARCHAR(254)",
    "phone": "CHAR(10)",
}


def q(name: str) -> str:
    """Quote a table/column name after checking it is safe."""
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,63}", name):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return f"`{name}`"


def table_ref(table: str, suffix: str = "") -> str:
    return f"{q(DATA_DB)}.{q(table + suffix)}"


def mysql_type(col: dict) -> str:
    if col["type"] == "decimal":
        return f"DECIMAL(15,{col.get('scale') or 2})"
    if col["type"] == "text":
        n = col.get("max_length") or 255
        return f"VARCHAR({n})" if n <= 255 else "TEXT"
    return MYSQL_TYPES[col["type"]]


def column_lines(columns, for_history=False):
    lines = []
    for c in columns:
        null = "NOT NULL" if c.get("required") and not for_history else "NULL"
        lines.append(f"  {q(c['name'])} {mysql_type(c)} {null}")
    return lines


def create_table_sql(table: str, columns: list, pipeline_name: str) -> str:
    lines = ["  `_id` BIGINT NOT NULL AUTO_INCREMENT"]
    lines += column_lines(columns)
    lines += [
        "  `_row_key` CHAR(64) NOT NULL COMMENT 'fingerprint of the unique key'",
        "  `_row_hash` CHAR(64) NOT NULL COMMENT 'fingerprint of all values'",
        "  `_run_id` INT NOT NULL COMMENT 'which run loaded this row'",
        "  `_source_file` VARCHAR(255) NOT NULL",
        "  `_source_line` INT NOT NULL",
        "  `_loaded_at` DATETIME NOT NULL",
        "  PRIMARY KEY (`_id`)",
        "  UNIQUE KEY `uq_row_key` (`_row_key`)",
        "  KEY `ix_run` (`_run_id`)",
    ]
    comment = pipeline_name.replace("'", "")[:60]
    return (f"CREATE TABLE {table_ref(table)} (\n" + ",\n".join(lines) +
            f"\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Inlet pipeline: {comment}'")


def create_history_sql(table: str, columns: list) -> str:
    """Before a run changes a row, the old version is copied here so the run can be undone."""
    lines = ["  `_hist_id` BIGINT NOT NULL AUTO_INCREMENT", "  `_id` BIGINT NOT NULL"] + column_lines(columns, for_history=True)
    lines += [
        "  `_row_key` CHAR(64) NOT NULL",
        "  `_row_hash` CHAR(64) NOT NULL",
        "  `_run_id` INT NOT NULL",
        "  `_source_file` VARCHAR(255) NOT NULL",
        "  `_source_line` INT NOT NULL",
        "  `_loaded_at` DATETIME NOT NULL",
        "  `_undo_run_id` INT NOT NULL COMMENT 'the run that replaced this version'",
        "  PRIMARY KEY (`_hist_id`)",
        "  KEY `ix_undo` (`_undo_run_id`)",
    ]
    return f"CREATE TABLE {table_ref(table, '__history')} (\n" + ",\n".join(lines) + "\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"


def all_columns(columns: list) -> list:
    return [c["name"] for c in columns] + SYSTEM_COLUMNS


def insert_staging_sql(staging: str, columns: list) -> str:
    cols = all_columns(columns)
    return (f"INSERT INTO {q(staging)} ({', '.join(q(c) for c in cols)}) "
            f"VALUES ({', '.join(['%s'] * len(cols))})")


def save_history_sql(table: str, staging: str, columns: list) -> str:
    cols = ["_id"] + all_columns(columns)
    return (f"INSERT INTO {table_ref(table, '__history')} ({', '.join(q(c) for c in cols)}, `_undo_run_id`)\n"
            f"SELECT {', '.join('t.' + q(c) for c in cols)}, %s\n"
            f"FROM {table_ref(table)} t JOIN {q(staging)} s ON t.`_row_key` = s.`_row_key`\n"
            f"WHERE t.`_row_hash` <> s.`_row_hash`")


def update_changed_sql(table: str, staging: str, columns: list) -> str:
    sets = ", ".join(f"t.{q(c)} = s.{q(c)}" for c in all_columns(columns) if c != "_row_key")
    return (f"UPDATE {table_ref(table)} t JOIN {q(staging)} s ON t.`_row_key` = s.`_row_key`\n"
            f"SET {sets}\n"
            f"WHERE t.`_row_hash` <> s.`_row_hash`")


def insert_new_sql(table: str, staging: str, columns: list) -> str:
    cols = all_columns(columns)
    return (f"INSERT INTO {table_ref(table)} ({', '.join(q(c) for c in cols)})\n"
            f"SELECT {', '.join('s.' + q(c) for c in cols)}\n"
            f"FROM {q(staging)} s LEFT JOIN {table_ref(table)} t ON t.`_row_key` = s.`_row_key`\n"
            f"WHERE t.`_id` IS NULL")


def undo_sql(table: str, columns: list) -> list:
    cols = ["_id"] + all_columns(columns)
    col_list = ", ".join(q(c) for c in cols)
    return [
        f"DELETE FROM {table_ref(table)} WHERE `_run_id` = %s",
        f"INSERT INTO {table_ref(table)} ({col_list})\nSELECT {col_list} FROM {table_ref(table, '__history')} WHERE `_undo_run_id` = %s",
        f"DELETE FROM {table_ref(table, '__history')} WHERE `_undo_run_id` = %s",
    ]
