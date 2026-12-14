"""Safe SQLite connection factory with foreign-key enforcement and read-only URI support."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from app.core.exceptions import DatabaseNotReadyError


def open_sqlite_connection(db_path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Open a SQLite connection with row factory and foreign keys enabled."""
    resolved = db_path.resolve()
    if readonly:
        if not resolved.is_file():
            raise DatabaseNotReadyError(
                f"SQLite database does not exist at {resolved}. Run scripts/prepare_data.py first.",
                details={"db_path": str(resolved)},
            )
        uri = f"file:{quote(str(resolved))}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA query_only = ON;")
        return conn

    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def sqlite_session(db_path: Path, *, readonly: bool = True) -> Iterator[sqlite3.Connection]:
    """Context-managed SQLite session ensuring deterministic connection close."""
    conn = open_sqlite_connection(db_path, readonly=readonly)
    try:
        yield conn
        if not readonly:
            conn.commit()
    except Exception:
        if not readonly:
            conn.rollback()
        raise
    finally:
        conn.close()
