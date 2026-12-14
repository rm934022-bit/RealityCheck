"""Parameterized SQLite PolicyRepository supporting exact section and subsection retrieval."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from app.core.exceptions import ResourceNotFoundError
from app.database.connection import sqlite_session
from app.schemas.policy import PolicySection

_SECTION_ID_NORM_RE = re.compile(r"^\s*(?:§|section|sec\.?)?\s*(\d+(?:\.\d+)?)\s*$", re.IGNORECASE)


def normalize_section_identifier(raw_section_id: str) -> str:
    """Normalize '1.2', '§1.2', or 'Section 1.2' into exact stored section ID '1.2'."""
    match = _SECTION_ID_NORM_RE.match(raw_section_id or "")
    return match.group(1) if match else (raw_section_id or "").strip()


def _row_to_policy_section(row: sqlite3.Row) -> PolicySection:
    return PolicySection(
        section_id=row["section_id"],
        parent_section_id=row["parent_section_id"],
        is_parent=bool(row["is_parent"]),
        title=row["title"],
        heading_markdown=row["heading_markdown"],
        body_text=row["body_text"],
        full_markdown=row["full_markdown"],
        referenced_sections=json.loads(row["referenced_sections_json"]),
        mentioned_rupee_amounts=json.loads(row["mentioned_rupee_amounts_json"]),
        policy_version=row["policy_version"],
        source_file=row["source_file"],
        display_order=int(row["display_order"]),
    )


class PolicyRepository:
    """Read-only SQLite PolicyRepository preserving original policy identifiers and text."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get_section(self, section_id: str) -> PolicySection | None:
        """Fetch a policy parent section (e.g. '1') or subsection (e.g. '3.1') by exact ID."""
        norm_id = normalize_section_identifier(section_id)
        if not norm_id:
            return None
        with sqlite_session(self._db_path, readonly=True) as conn:
            row = conn.execute(
                "SELECT * FROM policy_sections WHERE section_id = ?",
                (norm_id,),
            ).fetchone()
        return _row_to_policy_section(row) if row is not None else None

    def get_section_or_raise(self, section_id: str) -> PolicySection:
        """Fetch a policy section or raise ResourceNotFoundError."""
        section = self.get_section(section_id)
        if section is None:
            raise ResourceNotFoundError(
                f"Policy section {section_id!r} not found.",
                details={"section_id": section_id},
            )
        return section

    def list_sections(
        self,
        *,
        parent_only: bool = False,
        subsections_only: bool = False,
        parent_section_id: str | None = None,
    ) -> list[PolicySection]:
        """List policy sections in original document order with optional parent/child filters."""
        clauses: list[str] = ["1 = 1"]
        params: list[object] = []

        if parent_only and subsections_only:
            return []
        if parent_only:
            clauses.append("is_parent = 1")
        if subsections_only:
            clauses.append("is_parent = 0")
        if parent_section_id is not None:
            norm_parent = normalize_section_identifier(parent_section_id)
            clauses.append("(section_id = ? OR parent_section_id = ?)")
            params.extend([norm_parent, norm_parent])

        where_sql = " AND ".join(clauses)
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(
                f"SELECT * FROM policy_sections WHERE {where_sql} ORDER BY display_order ASC",
                tuple(params),
            ).fetchall()
        return [_row_to_policy_section(r) for r in rows]

    def get_subsections_for_parent(self, parent_section_id: str) -> list[PolicySection]:
        """Return all child subsections belonging to a parent section ID."""
        norm_parent = normalize_section_identifier(parent_section_id)
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT * FROM policy_sections WHERE parent_section_id = ? ORDER BY display_order ASC",
                (norm_parent,),
            ).fetchall()
        return [_row_to_policy_section(r) for r in rows]
