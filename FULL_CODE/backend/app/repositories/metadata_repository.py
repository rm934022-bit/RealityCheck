"""Read-only SQLite MetadataRepository for dataset checksums and readiness verification."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.core.exceptions import DatabaseNotReadyError
from app.database.connection import sqlite_session
from app.schemas.api import ReadyResponse


class MetadataRepository:
    """Queries dataset_metadata and table row counts to verify SQLite readiness."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get_all_metadata(self) -> dict[str, str]:
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT meta_key, meta_value FROM dataset_metadata ORDER BY meta_key ASC"
            ).fetchall()
        return {r["meta_key"]: r["meta_value"] for r in rows}

    def get_readiness(self) -> ReadyResponse:
        if not self._db_path.is_file():
            raise DatabaseNotReadyError(
                f"Database file not found at {self._db_path}.",
                details={"db_path": str(self._db_path)},
            )
        try:
            with sqlite_session(self._db_path, readonly=True) as conn:
                product_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM products").fetchone()["cnt"])
                policy_count = int(conn.execute("SELECT COUNT(*) AS cnt FROM policy_sections").fetchone()["cnt"])
                meta_rows = conn.execute("SELECT meta_key, meta_value FROM dataset_metadata").fetchall()
        except sqlite3.Error as exc:
            raise DatabaseNotReadyError(
                "Database schema is incomplete or unreadable.",
                details={"error": str(exc)},
            ) from exc

        meta = {r["meta_key"]: r["meta_value"] for r in meta_rows}
        if product_count <= 0 or policy_count <= 0:
            raise DatabaseNotReadyError(
                "Database is initialized but empty.",
                details={"product_count": product_count, "policy_section_count": policy_count},
            )

        return ReadyResponse(
            status="ready",
            database_ready=True,
            product_count=product_count,
            policy_section_count=policy_count,
            policy_version=meta.get("policy_version"),
            catalogue_sha256=meta.get("sha256_catalogue_csv"),
            imported_at_utc=meta.get("imported_at_utc"),
        )
