"""Transactional Sandbox Catalogue & Inventory Manager preserving Official Dataset immutability."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.admin.sandbox_sync import SandboxSynchronizer, invalidate_catalogue_caches
from app.admin.schemas import (
    AdminActionType,
    AdminAttributeSchemaItem,
    AdminAuditEntry,
    AdminAuditListResponse,
    AdminBulkStockUpdateRequest,
    AdminDashboardStatsResponse,
    AdminProductCreateRequest,
    AdminProductMutationResponse,
    AdminProductUpdateRequest,
    AdminSchemaResponse,
    AdminStockUpdateRequest,
    CatalogueMode,
    CatalogueModeStatusResponse,
    CategoryDistributionItem,
    SandboxResetRequest,
    SandboxResetResponse,
    SandboxSyncStatus,
)
from app.conversation.state_repository import ConversationStateRepository
from app.core.config import Settings
from app.core.exceptions import InvalidFilterError, RealityCheckError, ResourceNotFoundError
from app.database.connection import open_sqlite_connection, sqlite_session
from app.intelligence.attribute_registry import AttributeRegistry, get_cached_attribute_registry
from app.repositories.metadata_repository import MetadataRepository
from app.repositories.product_repository import ProductRepository, SortDirection, SortField, _row_to_product_out
from app.schemas.api import ProductOut
from app.schemas.catalogue import StockStatus, classify_attribute_value, detect_python_value_type
from app.services.catalogue_loader import extract_product_line

_ADMIN_STATE_DDL = """
CREATE TABLE IF NOT EXISTS admin_audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    product_id TEXT,
    previous_value_json TEXT,
    updated_value_json TEXT,
    timestamp_utc TEXT NOT NULL,
    admin_username TEXT NOT NULL,
    dataset_revision INTEGER NOT NULL,
    content_fingerprint TEXT NOT NULL,
    sync_status TEXT NOT NULL,
    sync_error TEXT,
    can_restore INTEGER NOT NULL DEFAULT 0,
    restored_from_audit_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_audit_product_id ON admin_audit_log(product_id);
CREATE INDEX IF NOT EXISTS idx_audit_action ON admin_audit_log(action);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON admin_audit_log(timestamp_utc DESC);

CREATE TABLE IF NOT EXISTS sandbox_sync_status (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    status TEXT NOT NULL,
    revision INTEGER NOT NULL,
    content_fingerprint TEXT NOT NULL,
    last_synced_at_utc TEXT,
    last_sync_duration_ms REAL NOT NULL DEFAULT 0.0,
    steps_completed_json TEXT NOT NULL DEFAULT '[]',
    last_error TEXT
);

CREATE TABLE IF NOT EXISTS sandbox_tombstones (
    product_id TEXT PRIMARY KEY,
    previous_value_json TEXT NOT NULL,
    deleted_at_utc TEXT NOT NULL,
    deleted_revision INTEGER NOT NULL,
    deleted_by TEXT NOT NULL
);
"""

_NON_NEGATIVE_NUMERIC_KEYS = frozenset(
    {"warranty_months", "discount_inr", "price_inr", "mrp_inr", "review_count"}
)


class DuplicateProductError(RealityCheckError):
    def __init__(self, product_id: str) -> None:
        super().__init__(
            f"Product ID {product_id!r} already exists in the catalogue.",
            code="DUPLICATE_PRODUCT_ID",
            http_status=409,
            details={"product_id": product_id},
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _product_to_snapshot(p: ProductOut) -> dict[str, Any]:
    return {
        "product_id": p.product_id,
        "title": p.title,
        "brand": p.brand,
        "category": p.category,
        "sub_category": p.sub_category,
        "description": p.description,
        "attributes": dict(p.attributes),
        "price_inr": int(p.price_inr),
        "mrp_inr": int(p.mrp_inr),
        "stock_status": p.stock_status.value,
        "rating": p.rating,
        "review_count": int(p.review_count),
    }


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class SandboxCatalogueManager:
    """Thread-safe coordinator managing isolated sandbox SQLite, FTS5, FAISS, tombstones & audit logs."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._official_db = settings.db_path.resolve()
        self._official_indexes = settings.indexes_dir.resolve()
        self._sandbox_db = settings.sandbox_db_path.resolve()
        self._sandbox_conv_db = settings.sandbox_conversations_db_path.resolve()
        self._sandbox_indexes = settings.sandbox_indexes_dir.resolve()
        self._admin_db = settings.sandbox_admin_db_path.resolve()
        self._data_dir = settings.data_dir.resolve()

        if self._sandbox_db == self._official_db:
            raise RuntimeError("Isolation violation: sandbox_db_path must not equal official db_path.")
        if self._sandbox_indexes == self._official_indexes:
            raise RuntimeError("Isolation violation: sandbox_indexes_dir must not equal official indexes_dir.")
        if self._sandbox_conv_db == settings.conversations_db_path.resolve():
            raise RuntimeError("Isolation violation: sandbox_conversations_db_path must be separate.")

        self._lock = threading.RLock()
        self._sync = SandboxSynchronizer(
            sandbox_db_path=self._sandbox_db,
            sandbox_indexes_dir=self._sandbox_indexes,
            admin_db_path=self._admin_db,
            models_dir=settings.models_dir,
            embedding_model_name=settings.embedding_model_name,
        )
        self._official_csv_sha_expected: str | None = None
        self._taxonomy_cache: dict[str, set[str]] | None = None

    @property
    def synchronizer(self) -> SandboxSynchronizer:
        return self._sync

    def _connect_admin(self) -> sqlite3.Connection:
        self._admin_db.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._admin_db), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_admin_schema(self) -> None:
        conn = self._connect_admin()
        try:
            conn.executescript(_ADMIN_STATE_DDL)
            conn.commit()
        finally:
            conn.close()

    def _check_official_checksum_ok(self) -> tuple[bool, int]:
        """Verify official SQLite & raw official catalogue CSV match without touching official files."""
        try:
            meta = MetadataRepository(self._official_db).get_all_metadata()
            ready = MetadataRepository(self._official_db).get_readiness()
            csv_path = self._data_dir / "catalogue.csv"
            if csv_path.is_file():
                if self._official_csv_sha_expected is None:
                    self._official_csv_sha_expected = meta.get("sha256_catalogue_csv")
                actual = _file_sha256(csv_path)
                return actual == meta.get("sha256_catalogue_csv"), ready.product_count
            return True, ready.product_count
        except Exception:
            return False, 0

    def is_sandbox_initialized(self) -> bool:
        return (
            self._sandbox_db.is_file()
            and (self._sandbox_indexes / "products.faiss").is_file()
            and (self._sandbox_indexes / "fts5_search.db").is_file()
            and self._admin_db.is_file()
        )

    def ensure_initialized(self) -> None:
        """Initialize isolated sandbox SQLite, FTS5/FAISS indexes, and conversation namespace if missing."""
        if self.is_sandbox_initialized():
            return
        with self._lock:
            self._init_admin_schema()
            if self.is_sandbox_initialized():
                return
            self._clone_official_to_sandbox_locked(clear_conversations=False)

    def _clone_official_to_sandbox_locked(self, *, clear_conversations: bool) -> None:
        if not self._official_db.is_file():
            raise RuntimeError(f"Official SQLite database missing at {self._official_db}")

        self._sandbox_db.parent.mkdir(parents=True, exist_ok=True)
        tmp_db = self._sandbox_db.with_name(f"{self._sandbox_db.name}.{os.getpid()}.tmp")
        # Clean WAL remnants if resetting
        for suffix in ("-wal", "-shm"):
            p_rem = Path(str(self._sandbox_db) + suffix)
            if p_rem.exists():
                p_rem.unlink()

        shutil.copy2(self._official_db, tmp_db)
        os.replace(tmp_db, self._sandbox_db)

        # Clone indexes directory atomically file-by-file
        self._sandbox_indexes.mkdir(parents=True, exist_ok=True)
        if self._official_indexes.is_dir():
            for item in self._official_indexes.iterdir():
                if item.is_file() and not item.name.endswith(".tmp"):
                    dst = self._sandbox_indexes / item.name
                    tmp_idx = dst.with_name(f"{item.name}.{os.getpid()}.tmp")
                    shutil.copy2(item, tmp_idx)
                    os.replace(tmp_idx, dst)

        # Stamp sandbox_revision = 1 inside sandbox dataset_metadata
        conn = open_sqlite_connection(self._sandbox_db, readonly=False)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                ("sandbox_revision", "1", _utc_now_iso()),
            )
            conn.commit()
        finally:
            conn.close()

        # Clear tombstones on fresh clone & ensure conversations DB exists cleanly
        self._init_admin_schema()
        aconn = self._connect_admin()
        try:
            aconn.execute("DELETE FROM sandbox_tombstones")
            aconn.commit()
        finally:
            aconn.close()

        if clear_conversations and self._sandbox_conv_db.exists():
            repo = ConversationStateRepository(self._sandbox_conv_db)
            repo.clear_all()
        else:
            ConversationStateRepository(self._sandbox_conv_db)

        invalidate_catalogue_caches(db_path=self._sandbox_db, indexes_dir=self._sandbox_indexes)
        self._sync.synchronize(revision=1, force_full_rebuild=False)

    def _current_sandbox_revision(self) -> int:
        if not self._sandbox_db.is_file():
            return 0
        with sqlite_session(self._sandbox_db, readonly=True) as conn:
            row = conn.execute(
                "SELECT meta_value FROM dataset_metadata WHERE meta_key = 'sandbox_revision'"
            ).fetchone()
        return int(row["meta_value"]) if row else 1

    def _official_taxonomy(self) -> dict[str, set[str]]:
        if self._taxonomy_cache is not None:
            return self._taxonomy_cache
        with sqlite_session(self._official_db, readonly=True) as conn:
            rows = conn.execute("SELECT DISTINCT category, sub_category FROM products").fetchall()
        tax: dict[str, set[str]] = {}
        for r in rows:
            tax.setdefault(r["category"], set()).add(r["sub_category"])
        self._taxonomy_cache = tax
        return tax

    def _validate_taxonomy(self, category: str, sub_category: str) -> None:
        tax = self._official_taxonomy()
        if category not in tax:
            raise InvalidFilterError(
                f"Unknown category {category!r}. Must be one of: {', '.join(sorted(tax))}.",
                details={"category": category, "allowed_categories": sorted(tax)},
            )
        if sub_category not in tax[category]:
            raise InvalidFilterError(
                f"Subcategory {sub_category!r} does not belong to category {category!r}.",
                details={
                    "category": category,
                    "sub_category": sub_category,
                    "allowed_sub_categories": sorted(tax[category]),
                },
            )

    def _validate_typed_attributes(self, attributes: dict[str, Any]) -> None:
        reg: AttributeRegistry = get_cached_attribute_registry(self._official_db)
        for ak, av in attributes.items():
            if av is None:
                continue
            vtype = detect_python_value_type(av)
            spec = reg.get(ak)
            if spec is not None and spec.value_types:
                allowed = set(spec.value_types)
                # Allow int cleanly where float is accepted (e.g. JSON parses '2.0' vs '2')
                numeric_ok = (vtype in ("int", "float")) and bool(allowed & {"int", "float"})
                if vtype not in allowed and not numeric_ok:
                    raise InvalidFilterError(
                        f"Attribute {ak!r} expects type {sorted(allowed)}, got {vtype} ({av!r}).",
                        details={"attribute": ak, "expected_types": sorted(allowed), "actual_type": vtype},
                    )
            if vtype in ("int", "float") and not isinstance(av, bool):
                num_v = float(av)
                if ak in _NON_NEGATIVE_NUMERIC_KEYS:
                    if num_v < 0:
                        raise InvalidFilterError(
                            f"Attribute {ak!r} must be >= 0, got {av!r}.",
                            details={"attribute": ak, "value": av},
                        )
                elif any(ak.endswith(s) for s in ("_w", "_ml", "_l", "_mah", "_mm", "_cm", "_m", "_in", "_ft", "_g", "_kg", "_hours", "_min")) or ak in ("gsm", "thread_count", "dpi", "spf", "pieces", "pack_of", "containers", "slices", "jars", "pages", "sheets", "wheels", "ports", "card_slots", "compartments"):
                    if num_v <= 0:
                        raise InvalidFilterError(
                            f"Measurement attribute {ak!r} must be positive (> 0), got {av!r}.",
                            details={"attribute": ak, "value": av},
                        )

    def _generate_unique_sku(self) -> str:
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        existing: set[str] = set()
        with sqlite_session(self._official_db, readonly=True) as conn:
            existing.update(r[0] for r in conn.execute("SELECT product_id FROM products").fetchall())
        with sqlite_session(self._sandbox_db, readonly=True) as conn:
            existing.update(r[0] for r in conn.execute("SELECT product_id FROM products").fetchall())
        aconn = self._connect_admin()
        try:
            existing.update(r[0] for r in aconn.execute("SELECT product_id FROM sandbox_tombstones").fetchall())
        finally:
            aconn.close()

        for _ in range(100):
            cand = "SKU-SBX" + "".join(secrets.choice(alphabet) for _ in range(5))
            if cand not in existing:
                return cand
        raise RuntimeError("Unable to allocate unique sandbox product identifier.")

    def _upsert_product_sqlite(
        self,
        conn: sqlite3.Connection,
        *,
        product_id: str,
        title: str,
        brand: str,
        category: str,
        sub_category: str,
        description: str,
        attributes: dict[str, Any],
        price_inr: int,
        mrp_inr: int,
        stock_status: StockStatus,
        rating: float | None,
        review_count: int,
        new_revision: int,
    ) -> None:
        discount_inr = int(mrp_inr - price_inr)
        full_line, base_line = extract_product_line(brand, title)
        attrs_json = json.dumps(attributes, ensure_ascii=False)

        conn.execute(
            """
            INSERT INTO products (
                product_id, title, title_lower, brand, brand_lower,
                product_line, product_line_lower, base_product_line, base_product_line_lower,
                category, category_lower, sub_category, sub_category_lower,
                description, attributes_json, price_inr, mrp_inr, discount_inr,
                stock_status, rating, review_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET
                title = excluded.title,
                title_lower = excluded.title_lower,
                brand = excluded.brand,
                brand_lower = excluded.brand_lower,
                product_line = excluded.product_line,
                product_line_lower = excluded.product_line_lower,
                base_product_line = excluded.base_product_line,
                base_product_line_lower = excluded.base_product_line_lower,
                category = excluded.category,
                category_lower = excluded.category_lower,
                sub_category = excluded.sub_category,
                sub_category_lower = excluded.sub_category_lower,
                description = excluded.description,
                attributes_json = excluded.attributes_json,
                price_inr = excluded.price_inr,
                mrp_inr = excluded.mrp_inr,
                discount_inr = excluded.discount_inr,
                stock_status = excluded.stock_status,
                rating = excluded.rating,
                review_count = excluded.review_count
            """,
            (
                product_id,
                title,
                title.strip().lower(),
                brand,
                brand.strip().lower(),
                full_line,
                full_line.lower() if full_line else None,
                base_line,
                base_line.lower() if base_line else None,
                category,
                category.strip().lower(),
                sub_category,
                sub_category.strip().lower(),
                description,
                attrs_json,
                int(price_inr),
                int(mrp_inr),
                discount_inr,
                stock_status.value,
                rating,
                int(review_count),
            ),
        )

        conn.execute("DELETE FROM product_attribute_items WHERE product_id = ?", (product_id,))
        conn.execute("DELETE FROM product_attributes WHERE product_id = ?", (product_id,))

        attr_tuples: list[tuple[Any, ...]] = []
        item_tuples: list[tuple[Any, ...]] = []
        for ak, av in attributes.items():
            vtype = detect_python_value_type(av)
            vstate = classify_attribute_value(present=True, value=av).value
            str_val = av if vtype == "str" else None
            str_low = av.strip().lower() if vtype == "str" else None
            bool_val = (1 if av else 0) if vtype == "bool" else None
            int_val = int(av) if vtype == "int" else None
            float_val = float(av) if vtype in ("int", "float") else None
            if vtype == "list":
                for idx, elem in enumerate(av):
                    etype = detect_python_value_type(elem)
                    item_tuples.append(
                        (
                            product_id,
                            ak,
                            idx,
                            etype,
                            elem if etype == "str" else None,
                            elem.strip().lower() if etype == "str" else None,
                            float(elem) if etype in ("int", "float") else None,
                            (1 if elem else 0) if etype == "bool" else None,
                        )
                    )
            attr_tuples.append(
                (
                    product_id,
                    ak,
                    vtype,
                    vstate,
                    str_val,
                    str_low,
                    int_val,
                    float_val,
                    bool_val,
                    json.dumps(av, ensure_ascii=False),
                )
            )
        if attr_tuples:
            conn.executemany(
                "INSERT INTO product_attributes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                attr_tuples,
            )
        if item_tuples:
            conn.executemany(
                "INSERT INTO product_attribute_items VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                item_tuples,
            )
        conn.execute(
            "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
            ("sandbox_revision", str(new_revision), _utc_now_iso()),
        )

    def _record_audit(
        self,
        *,
        action: AdminActionType,
        product_id: str | None,
        previous_value: dict[str, Any] | None,
        updated_value: dict[str, Any] | None,
        admin_username: str,
        sync_status: SandboxSyncStatus,
        can_restore: bool,
        restored_from_audit_id: int | None = None,
    ) -> AdminAuditEntry:
        now = _utc_now_iso()
        aconn = self._connect_admin()
        try:
            cur = aconn.execute(
                """
                INSERT INTO admin_audit_log (
                    action, product_id, previous_value_json, updated_value_json,
                    timestamp_utc, admin_username, dataset_revision, content_fingerprint,
                    sync_status, sync_error, can_restore, restored_from_audit_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action,
                    product_id,
                    json.dumps(previous_value, ensure_ascii=False) if previous_value is not None else None,
                    json.dumps(updated_value, ensure_ascii=False) if updated_value is not None else None,
                    now,
                    admin_username,
                    sync_status.revision,
                    sync_status.content_fingerprint,
                    sync_status.status,
                    sync_status.last_error,
                    1 if can_restore else 0,
                    restored_from_audit_id,
                ),
            )
            audit_id = int(cur.lastrowid)
            aconn.commit()
        finally:
            aconn.close()

        return AdminAuditEntry(
            audit_id=audit_id,
            action=action,
            product_id=product_id,
            previous_value=previous_value,
            updated_value=updated_value,
            timestamp_utc=now,
            admin_username=admin_username,
            dataset_revision=sync_status.revision,
            content_fingerprint=sync_status.content_fingerprint,
            sync_status=sync_status.status,
            sync_error=sync_status.last_error,
            can_restore=can_restore,
            restored_from_audit_id=restored_from_audit_id,
        )

    def _row_to_audit_entry(self, r: sqlite3.Row) -> AdminAuditEntry:
        return AdminAuditEntry(
            audit_id=int(r["audit_id"]),
            action=r["action"],
            product_id=r["product_id"],
            previous_value=json.loads(r["previous_value_json"]) if r["previous_value_json"] else None,
            updated_value=json.loads(r["updated_value_json"]) if r["updated_value_json"] else None,
            timestamp_utc=r["timestamp_utc"],
            admin_username=r["admin_username"],
            dataset_revision=int(r["dataset_revision"]),
            content_fingerprint=r["content_fingerprint"],
            sync_status=r["sync_status"],
            sync_error=r["sync_error"],
            can_restore=bool(r["can_restore"]),
            restored_from_audit_id=r["restored_from_audit_id"],
        )

    # ------------------------------------------------------------------
    # Public / Status & Admin Schema Read Operations
    # ------------------------------------------------------------------

    def get_mode_status(self, active_mode: CatalogueMode) -> CatalogueModeStatusResponse:
        official_ok, official_cnt = self._check_official_checksum_ok()
        sbx_init = self.is_sandbox_initialized()
        if sbx_init:
            st = self._sync.get_status()
            return CatalogueModeStatusResponse(
                active_mode=active_mode,
                official_immutable=True,
                official_checksum_ok=official_ok,
                official_product_count=official_cnt,
                sandbox_initialized=True,
                sandbox_product_count=st.product_count,
                sandbox_revision=st.revision,
                sandbox_fingerprint=st.content_fingerprint,
                sync_status=st.status,
                last_sync_error=st.last_error,
            )
        return CatalogueModeStatusResponse(
            active_mode=active_mode,
            official_immutable=True,
            official_checksum_ok=official_ok,
            official_product_count=official_cnt,
            sandbox_initialized=False,
            sandbox_product_count=0,
            sandbox_revision=0,
            sandbox_fingerprint="",
            sync_status="uninitialized",
            last_sync_error=None,
        )

    def get_dashboard_stats(self) -> AdminDashboardStatsResponse:
        self.ensure_initialized()
        with self._lock:
            sync_st = self._sync.get_status()
            official_ok, official_cnt = self._check_official_checksum_ok()

            with sqlite_session(self._sandbox_db, readonly=True) as conn:
                counts_row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_products,
                        SUM(CASE WHEN stock_status = 'in_stock' THEN 1 ELSE 0 END) AS in_stock,
                        SUM(CASE WHEN stock_status = 'low_stock' THEN 1 ELSE 0 END) AS low_stock,
                        SUM(CASE WHEN stock_status = 'out_of_stock' THEN 1 ELSE 0 END) AS out_of_stock
                    FROM products
                    """
                ).fetchone()
                cat_rows = conn.execute(
                    """
                    SELECT
                        category,
                        COUNT(*) AS total,
                        SUM(CASE WHEN stock_status = 'in_stock' THEN 1 ELSE 0 END) AS in_stock,
                        SUM(CASE WHEN stock_status = 'low_stock' THEN 1 ELSE 0 END) AS low_stock,
                        SUM(CASE WHEN stock_status = 'out_of_stock' THEN 1 ELSE 0 END) AS out_of_stock
                    FROM products
                    GROUP BY category
                    ORDER BY total DESC, category ASC
                    """
                ).fetchall()

            aconn = self._connect_admin()
            try:
                archived_cnt = int(aconn.execute("SELECT COUNT(*) FROM sandbox_tombstones").fetchone()[0])
                recent_rows = aconn.execute(
                    "SELECT * FROM admin_audit_log ORDER BY audit_id DESC LIMIT 12"
                ).fetchall()
                recent_prod_rows = aconn.execute(
                    "SELECT * FROM admin_audit_log WHERE product_id IS NOT NULL ORDER BY audit_id DESC LIMIT 8"
                ).fetchall()
            finally:
                aconn.close()

            conv_repo = ConversationStateRepository(self._sandbox_conv_db)
            conv_cnt = conv_repo.count_conversations()

            return AdminDashboardStatsResponse(
                total_products=int(counts_row["total_products"] or 0),
                in_stock_count=int(counts_row["in_stock"] or 0),
                low_stock_count=int(counts_row["low_stock"] or 0),
                out_of_stock_count=int(counts_row["out_of_stock"] or 0),
                archived_count=archived_cnt,
                category_distribution=[
                    CategoryDistributionItem(
                        category=r["category"],
                        total=int(r["total"]),
                        in_stock=int(r["in_stock"] or 0),
                        low_stock=int(r["low_stock"] or 0),
                        out_of_stock=int(r["out_of_stock"] or 0),
                    )
                    for r in cat_rows
                ],
                recently_modified=[self._row_to_audit_entry(r) for r in recent_prod_rows],
                recent_activity=[self._row_to_audit_entry(r) for r in recent_rows],
                index_sync=sync_st,
                sandbox_revision=sync_st.revision,
                sandbox_fingerprint=sync_st.content_fingerprint,
                official_checksum_ok=official_ok,
                official_product_count=official_cnt,
                sandbox_conversations_count=conv_cnt,
            )

    def get_schema_metadata(self) -> AdminSchemaResponse:
        self.ensure_initialized()
        tax = self._official_taxonomy()
        with sqlite_session(self._sandbox_db, readonly=True) as conn:
            brands = [r[0] for r in conn.execute("SELECT DISTINCT brand FROM products ORDER BY brand ASC").fetchall()]
        reg = get_cached_attribute_registry(self._official_db)
        attr_items = [
            AdminAttributeSchemaItem(
                key=k,
                value_types=list(spec.value_types),
                observed_unit=spec.observed_unit,
                applicable_categories=list(spec.applicable_categories),
                applicable_sub_categories=list(spec.applicable_sub_categories),
                sample_values=list(spec.sample_values[:8]),
                populated_count=spec.populated_count,
            )
            for k, spec in reg.specs.items()
        ]
        return AdminSchemaResponse(
            categories=sorted(tax.keys()),
            sub_categories_by_category={k: sorted(v) for k, v in sorted(tax.items())},
            brands=brands,
            stock_statuses=[s.value for s in StockStatus],
            attributes=attr_items,
        )

    def list_sandbox_products(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        q: str | None = None,
        category: str | None = None,
        sub_category: str | None = None,
        brand: str | None = None,
        stock_status: StockStatus | None = None,
        sort_by: SortField = "product_id",
        sort_dir: SortDirection = "asc",
    ) -> tuple[list[ProductOut], int]:
        self.ensure_initialized()
        if not q or not q.strip():
            repo = ProductRepository(self._sandbox_db)
            return repo.list_products(
                limit=limit,
                offset=offset,
                sort_by=sort_by,
                sort_dir=sort_dir,
                category=category,
                sub_category=sub_category,
                brand=brand,
                stock_status=stock_status,
            )

        # Clean parameterized search across SKU, title, brand, product line
        allowed_sort = {
            "product_id": "p.product_id",
            "price_inr": "p.price_inr",
            "mrp_inr": "p.mrp_inr",
            "rating": "p.rating",
            "review_count": "p.review_count",
            "title": "p.title",
        }
        repo = ProductRepository(self._sandbox_db)
        where_sql, params = repo._build_filter_where_clause(
            category=category,
            sub_category=sub_category,
            brand=brand,
            stock_status=stock_status,
        )
        term = f"%{q.strip().lower()}%"
        where_sql += " AND (LOWER(p.product_id) LIKE ? OR p.title_lower LIKE ? OR p.brand_lower LIKE ? OR COALESCE(p.product_line_lower, '') LIKE ?)"
        params.extend([term, term, term, term])
        sort_col = allowed_sort.get(sort_by, "p.product_id")
        dir_sql = "ASC" if sort_dir == "asc" else "DESC"
        null_sql = "NULLS LAST" if sort_by == "rating" else ""
        with sqlite_session(self._sandbox_db, readonly=True) as conn:
            total = int(conn.execute(f"SELECT COUNT(*) FROM products p WHERE {where_sql}", tuple(params)).fetchone()[0])
            rows = conn.execute(
                f"SELECT * FROM products p WHERE {where_sql} ORDER BY {sort_col} {dir_sql} {null_sql}, p.product_id ASC LIMIT ? OFFSET ?",
                tuple([*params, limit, offset]),
            ).fetchall()
        return [_row_to_product_out(r) for r in rows], total

    def get_tombstone(self, product_id: str) -> dict[str, Any] | None:
        if not self._admin_db.is_file():
            return None
        aconn = self._connect_admin()
        try:
            row = aconn.execute(
                "SELECT * FROM sandbox_tombstones WHERE product_id = ?",
                (product_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                "product_id": row["product_id"],
                "archived": True,
                "deleted_at_utc": row["deleted_at_utc"],
                "deleted_revision": int(row["deleted_revision"]),
                "previous_value": json.loads(row["previous_value_json"]),
            }
        finally:
            aconn.close()

    # ------------------------------------------------------------------
    # Transactional Admin Mutations + Dynamic Retrieval Synchronization
    # ------------------------------------------------------------------

    def create_product(
        self,
        payload: AdminProductCreateRequest,
        *,
        admin_username: str,
    ) -> AdminProductMutationResponse:
        self.ensure_initialized()
        with self._lock:
            self._validate_taxonomy(payload.category, payload.sub_category)
            self._validate_typed_attributes(payload.attributes)

            pid = payload.product_id or self._generate_unique_sku()
            with sqlite_session(self._sandbox_db, readonly=True) as conn:
                if conn.execute("SELECT 1 FROM products WHERE product_id = ?", (pid,)).fetchone() is not None:
                    raise DuplicateProductError(pid)
            with sqlite_session(self._official_db, readonly=True) as conn:
                if conn.execute("SELECT 1 FROM products WHERE product_id = ?", (pid,)).fetchone() is not None:
                    raise DuplicateProductError(pid)

            new_rev = self._current_sandbox_revision() + 1
            conn = open_sqlite_connection(self._sandbox_db, readonly=False)
            try:
                self._upsert_product_sqlite(
                    conn,
                    product_id=pid,
                    title=payload.title,
                    brand=payload.brand,
                    category=payload.category,
                    sub_category=payload.sub_category,
                    description=payload.description,
                    attributes=payload.attributes,
                    price_inr=payload.price_inr,
                    mrp_inr=payload.mrp_inr,
                    stock_status=payload.stock_status,
                    rating=payload.rating,
                    review_count=payload.review_count,
                    new_revision=new_rev,
                )
                conn.commit()
            finally:
                conn.close()

            # Remove from tombstones if reusing an old ID via recreate
            aconn = self._connect_admin()
            try:
                aconn.execute("DELETE FROM sandbox_tombstones WHERE product_id = ?", (pid,))
                aconn.commit()
            finally:
                aconn.close()

            sync_st = self._sync.synchronize(
                revision=new_rev,
                fts_upsert_ids=[pid],
                semantic_upsert_ids=[pid],
            )
            created = ProductRepository(self._sandbox_db).get_by_id_or_raise(pid)
            audit = self._record_audit(
                action="CREATE",
                product_id=pid,
                previous_value=None,
                updated_value=_product_to_snapshot(created),
                admin_username=admin_username,
                sync_status=sync_st,
                can_restore=True,
            )
            return AdminProductMutationResponse(
                product=created,
                updated_count=1,
                audit_entry=audit,
                sync_status=sync_st,
            )

    def update_product(
        self,
        product_id: str,
        payload: AdminProductUpdateRequest,
        *,
        admin_username: str,
    ) -> AdminProductMutationResponse:
        self.ensure_initialized()
        with self._lock:
            existing = ProductRepository(self._sandbox_db).get_by_id(product_id)
            if existing is None:
                raise ResourceNotFoundError(
                    f"Sandbox product {product_id!r} not found.",
                    details={"product_id": product_id},
                )
            self._validate_taxonomy(payload.category, payload.sub_category)
            self._validate_typed_attributes(payload.attributes)

            prev_snap = _product_to_snapshot(existing)
            new_rev = self._current_sandbox_revision() + 1

            semantic_changed = (
                payload.title != existing.title
                or payload.brand != existing.brand
                or payload.category != existing.category
                or payload.sub_category != existing.sub_category
                or payload.description != existing.description
                or payload.attributes != existing.attributes
            )

            conn = open_sqlite_connection(self._sandbox_db, readonly=False)
            try:
                self._upsert_product_sqlite(
                    conn,
                    product_id=product_id,
                    title=payload.title,
                    brand=payload.brand,
                    category=payload.category,
                    sub_category=payload.sub_category,
                    description=payload.description,
                    attributes=payload.attributes,
                    price_inr=payload.price_inr,
                    mrp_inr=payload.mrp_inr,
                    stock_status=payload.stock_status,
                    rating=payload.rating,
                    review_count=payload.review_count,
                    new_revision=new_rev,
                )
                conn.commit()
            finally:
                conn.close()

            sync_st = self._sync.synchronize(
                revision=new_rev,
                fts_upsert_ids=[product_id] if semantic_changed else [],
                semantic_upsert_ids=[product_id] if semantic_changed else [],
            )
            updated = ProductRepository(self._sandbox_db).get_by_id_or_raise(product_id)
            audit = self._record_audit(
                action="UPDATE",
                product_id=product_id,
                previous_value=prev_snap,
                updated_value=_product_to_snapshot(updated),
                admin_username=admin_username,
                sync_status=sync_st,
                can_restore=True,
            )
            return AdminProductMutationResponse(
                product=updated,
                updated_count=1,
                audit_entry=audit,
                sync_status=sync_st,
            )

    def update_stock(
        self,
        product_id: str,
        payload: AdminStockUpdateRequest,
        *,
        admin_username: str,
    ) -> AdminProductMutationResponse:
        self.ensure_initialized()
        with self._lock:
            existing = ProductRepository(self._sandbox_db).get_by_id(product_id)
            if existing is None:
                raise ResourceNotFoundError(
                    f"Sandbox product {product_id!r} not found.",
                    details={"product_id": product_id},
                )
            prev_snap = {"stock_status": existing.stock_status.value}
            new_rev = self._current_sandbox_revision() + 1

            conn = open_sqlite_connection(self._sandbox_db, readonly=False)
            try:
                conn.execute(
                    "UPDATE products SET stock_status = ? WHERE product_id = ?",
                    (payload.stock_status.value, product_id),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                    ("sandbox_revision", str(new_rev), _utc_now_iso()),
                )
                conn.commit()
            finally:
                conn.close()

            sync_st = self._sync.synchronize(revision=new_rev)
            updated = ProductRepository(self._sandbox_db).get_by_id_or_raise(product_id)
            upd_snap = {"stock_status": updated.stock_status.value}
            if payload.reason:
                upd_snap["reason"] = payload.reason
            audit = self._record_audit(
                action="STOCK_UPDATE",
                product_id=product_id,
                previous_value=prev_snap,
                updated_value=upd_snap,
                admin_username=admin_username,
                sync_status=sync_st,
                can_restore=True,
            )
            return AdminProductMutationResponse(
                product=updated,
                updated_count=1,
                audit_entry=audit,
                sync_status=sync_st,
            )

    def bulk_update_stock(
        self,
        payload: AdminBulkStockUpdateRequest,
        *,
        admin_username: str,
    ) -> AdminProductMutationResponse:
        self.ensure_initialized()
        with self._lock:
            clean_ids = list(dict.fromkeys(pid.strip().upper() for pid in payload.product_ids if pid.strip()))
            if not clean_ids:
                raise InvalidFilterError("At least one valid product_id must be provided.")
            repo = ProductRepository(self._sandbox_db)
            found = repo.get_many_by_ids(clean_ids)
            if len(found) != len(clean_ids):
                found_set = {p.product_id for p in found}
                missing = [pid for pid in clean_ids if pid not in found_set]
                raise ResourceNotFoundError(
                    f"One or more product IDs not found in sandbox: {missing}",
                    details={"missing_product_ids": missing},
                )

            prev_map = {p.product_id: p.stock_status.value for p in found}
            new_rev = self._current_sandbox_revision() + 1

            conn = open_sqlite_connection(self._sandbox_db, readonly=False)
            try:
                placeholders = ", ".join("?" for _ in clean_ids)
                conn.execute(
                    f"UPDATE products SET stock_status = ? WHERE product_id IN ({placeholders})",
                    (payload.stock_status.value, *clean_ids),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                    ("sandbox_revision", str(new_rev), _utc_now_iso()),
                )
                conn.commit()
            finally:
                conn.close()

            sync_st = self._sync.synchronize(revision=new_rev)
            audit = self._record_audit(
                action="BULK_STOCK_UPDATE",
                product_id=None,
                previous_value={"stock_statuses": prev_map},
                updated_value={
                    "stock_status": payload.stock_status.value,
                    "product_ids": clean_ids,
                    **({"reason": payload.reason} if payload.reason else {}),
                },
                admin_username=admin_username,
                sync_status=sync_st,
                can_restore=True,
            )
            return AdminProductMutationResponse(
                product=None,
                updated_count=len(clean_ids),
                audit_entry=audit,
                sync_status=sync_st,
            )

    def delete_product(
        self,
        product_id: str,
        *,
        admin_username: str,
    ) -> AdminProductMutationResponse:
        self.ensure_initialized()
        with self._lock:
            existing = ProductRepository(self._sandbox_db).get_by_id(product_id)
            if existing is None:
                raise ResourceNotFoundError(
                    f"Sandbox product {product_id!r} not found.",
                    details={"product_id": product_id},
                )
            prev_snap = _product_to_snapshot(existing)
            new_rev = self._current_sandbox_revision() + 1
            now = _utc_now_iso()

            conn = open_sqlite_connection(self._sandbox_db, readonly=False)
            try:
                conn.execute("DELETE FROM products WHERE product_id = ?", (product_id,))
                conn.execute(
                    "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                    ("sandbox_revision", str(new_rev), now),
                )
                conn.commit()
            finally:
                conn.close()

            aconn = self._connect_admin()
            try:
                aconn.execute(
                    """
                    INSERT OR REPLACE INTO sandbox_tombstones (
                        product_id, previous_value_json, deleted_at_utc, deleted_revision, deleted_by
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (product_id, json.dumps(prev_snap, ensure_ascii=False), now, new_rev, admin_username),
                )
                aconn.commit()
            finally:
                aconn.close()

            sync_st = self._sync.synchronize(revision=new_rev, delete_ids=[product_id])
            audit = self._record_audit(
                action="DELETE",
                product_id=product_id,
                previous_value=prev_snap,
                updated_value=None,
                admin_username=admin_username,
                sync_status=sync_st,
                can_restore=True,
            )
            return AdminProductMutationResponse(
                product=None,
                deleted_product_id=product_id,
                updated_count=1,
                audit_entry=audit,
                sync_status=sync_st,
            )

    def list_audit_entries(
        self,
        *,
        limit: int = 25,
        offset: int = 0,
        action: str | None = None,
        product_id: str | None = None,
        q: str | None = None,
    ) -> AdminAuditListResponse:
        self.ensure_initialized()
        clauses: list[str] = ["1=1"]
        params: list[Any] = []
        if action:
            clauses.append("action = ?")
            params.append(action)
        if product_id:
            clauses.append("product_id = ?")
            params.append(product_id.strip().upper())
        if q and q.strip():
            term = f"%{q.strip().lower()}%"
            clauses.append(
                "(LOWER(COALESCE(product_id, '')) LIKE ? OR LOWER(action) LIKE ? OR "
                "LOWER(admin_username) LIKE ? OR LOWER(COALESCE(updated_value_json, '')) LIKE ? OR "
                "LOWER(COALESCE(previous_value_json, '')) LIKE ?)"
            )
            params.extend([term, term, term, term, term])
        where_sql = " AND ".join(clauses)
        aconn = self._connect_admin()
        try:
            total = int(aconn.execute(f"SELECT COUNT(*) FROM admin_audit_log WHERE {where_sql}", tuple(params)).fetchone()[0])
            rows = aconn.execute(
                f"SELECT * FROM admin_audit_log WHERE {where_sql} ORDER BY audit_id DESC LIMIT ? OFFSET ?",
                tuple([*params, limit, offset]),
            ).fetchall()
        finally:
            aconn.close()
        return AdminAuditListResponse(
            total=total,
            limit=limit,
            offset=offset,
            items=[self._row_to_audit_entry(r) for r in rows],
        )

    def restore_from_audit(
        self,
        audit_id: int,
        *,
        admin_username: str,
    ) -> AdminProductMutationResponse:
        self.ensure_initialized()
        with self._lock:
            aconn = self._connect_admin()
            try:
                row = aconn.execute(
                    "SELECT * FROM admin_audit_log WHERE audit_id = ?",
                    (audit_id,),
                ).fetchone()
            finally:
                aconn.close()
            if row is None:
                raise ResourceNotFoundError(f"Audit entry {audit_id} not found.")
            entry = self._row_to_audit_entry(row)
            if not entry.can_restore:
                raise InvalidFilterError(f"Audit entry {audit_id} ({entry.action}) cannot be restored automatically.")

            new_rev = self._current_sandbox_revision() + 1

            # Restore DELETE / UPDATE (re-upsert snapshot cleanly)
            if entry.action in ("DELETE", "UPDATE") and entry.previous_value and entry.product_id:
                snap = entry.previous_value
                pid = entry.product_id
                conn = open_sqlite_connection(self._sandbox_db, readonly=False)
                try:
                    self._upsert_product_sqlite(
                        conn,
                        product_id=pid,
                        title=str(snap["title"]),
                        brand=str(snap["brand"]),
                        category=str(snap["category"]),
                        sub_category=str(snap["sub_category"]),
                        description=str(snap["description"]),
                        attributes=dict(snap.get("attributes") or {}),
                        price_inr=int(snap["price_inr"]),
                        mrp_inr=int(snap["mrp_inr"]),
                        stock_status=StockStatus(snap["stock_status"]),
                        rating=snap.get("rating"),
                        review_count=int(snap.get("review_count", 0)),
                        new_revision=new_rev,
                    )
                    conn.commit()
                finally:
                    conn.close()

                aconn = self._connect_admin()
                try:
                    aconn.execute("DELETE FROM sandbox_tombstones WHERE product_id = ?", (pid,))
                    aconn.commit()
                finally:
                    aconn.close()

                sync_st = self._sync.synchronize(
                    revision=new_rev,
                    fts_upsert_ids=[pid],
                    semantic_upsert_ids=[pid],
                )
                restored_prod = ProductRepository(self._sandbox_db).get_by_id_or_raise(pid)
                audit = self._record_audit(
                    action="RESTORE",
                    product_id=pid,
                    previous_value=entry.updated_value,
                    updated_value=_product_to_snapshot(restored_prod),
                    admin_username=admin_username,
                    sync_status=sync_st,
                    can_restore=False,
                    restored_from_audit_id=audit_id,
                )
                return AdminProductMutationResponse(
                    product=restored_prod,
                    updated_count=1,
                    audit_entry=audit,
                    sync_status=sync_st,
                )

            # Restore STOCK_UPDATE
            if entry.action == "STOCK_UPDATE" and entry.previous_value and entry.product_id:
                prev_stock = StockStatus(entry.previous_value["stock_status"])
                pid = entry.product_id
                conn = open_sqlite_connection(self._sandbox_db, readonly=False)
                try:
                    conn.execute("UPDATE products SET stock_status = ? WHERE product_id = ?", (prev_stock.value, pid))
                    conn.execute(
                        "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                        ("sandbox_revision", str(new_rev), _utc_now_iso()),
                    )
                    conn.commit()
                finally:
                    conn.close()
                sync_st = self._sync.synchronize(revision=new_rev)
                restored_prod = ProductRepository(self._sandbox_db).get_by_id_or_raise(pid)
                audit = self._record_audit(
                    action="RESTORE",
                    product_id=pid,
                    previous_value=entry.updated_value,
                    updated_value={"stock_status": prev_stock.value},
                    admin_username=admin_username,
                    sync_status=sync_st,
                    can_restore=False,
                    restored_from_audit_id=audit_id,
                )
                return AdminProductMutationResponse(
                    product=restored_prod,
                    updated_count=1,
                    audit_entry=audit,
                    sync_status=sync_st,
                )

            # Restore BULK_STOCK_UPDATE
            if entry.action == "BULK_STOCK_UPDATE" and entry.previous_value and "stock_statuses" in entry.previous_value:
                stock_map: dict[str, str] = entry.previous_value["stock_statuses"]
                conn = open_sqlite_connection(self._sandbox_db, readonly=False)
                try:
                    for bpid, bstatus in stock_map.items():
                        conn.execute("UPDATE products SET stock_status = ? WHERE product_id = ?", (bstatus, bpid))
                    conn.execute(
                        "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                        ("sandbox_revision", str(new_rev), _utc_now_iso()),
                    )
                    conn.commit()
                finally:
                    conn.close()
                sync_st = self._sync.synchronize(revision=new_rev)
                audit = self._record_audit(
                    action="RESTORE",
                    product_id=None,
                    previous_value=entry.updated_value,
                    updated_value={"stock_statuses": stock_map},
                    admin_username=admin_username,
                    sync_status=sync_st,
                    can_restore=False,
                    restored_from_audit_id=audit_id,
                )
                return AdminProductMutationResponse(
                    product=None,
                    updated_count=len(stock_map),
                    audit_entry=audit,
                    sync_status=sync_st,
                )

            # Restore CREATE (removes the created product)
            if entry.action == "CREATE" and entry.product_id:
                pid = entry.product_id
                existing = ProductRepository(self._sandbox_db).get_by_id(pid)
                if existing is None:
                    raise ResourceNotFoundError(f"Created product {pid!r} was already removed.")
                prev_snap = _product_to_snapshot(existing)
                conn = open_sqlite_connection(self._sandbox_db, readonly=False)
                try:
                    conn.execute("DELETE FROM products WHERE product_id = ?", (pid,))
                    conn.execute(
                        "INSERT OR REPLACE INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                        ("sandbox_revision", str(new_rev), _utc_now_iso()),
                    )
                    conn.commit()
                finally:
                    conn.close()
                sync_st = self._sync.synchronize(revision=new_rev, delete_ids=[pid])
                audit = self._record_audit(
                    action="RESTORE",
                    product_id=pid,
                    previous_value=prev_snap,
                    updated_value=None,
                    admin_username=admin_username,
                    sync_status=sync_st,
                    can_restore=False,
                    restored_from_audit_id=audit_id,
                )
                return AdminProductMutationResponse(
                    product=None,
                    deleted_product_id=pid,
                    updated_count=1,
                    audit_entry=audit,
                    sync_status=sync_st,
                )

            raise InvalidFilterError(f"Cannot restore audit entry {audit_id} ({entry.action}).")

    def rebuild_indexes(self, *, admin_username: str) -> SandboxSyncStatus:
        self.ensure_initialized()
        with self._lock:
            rev = self._current_sandbox_revision()
            st = self._sync.synchronize(revision=rev, force_full_rebuild=True)
            self._record_audit(
                action="INDEX_REBUILD",
                product_id=None,
                previous_value=None,
                updated_value={"fts5_current": st.fts5_current, "faiss_current": st.faiss_current},
                admin_username=admin_username,
                sync_status=st,
                can_restore=False,
            )
            return st

    def reset_sandbox(
        self,
        payload: SandboxResetRequest,
        *,
        admin_username: str,
    ) -> SandboxResetResponse:
        if not payload.confirm:
            raise InvalidFilterError("Sandbox reset requires confirm=true.")
        with self._lock:
            self._init_admin_schema()
            self._clone_official_to_sandbox_locked(clear_conversations=payload.clear_conversations)
            st = self._sync.get_status()
            self._record_audit(
                action="SANDBOX_RESET",
                product_id=None,
                previous_value=None,
                updated_value={
                    "product_count": st.product_count,
                    "clear_conversations": payload.clear_conversations,
                },
                admin_username=admin_username,
                sync_status=st,
                can_restore=False,
            )
            return SandboxResetResponse(
                reset_completed=True,
                product_count=st.product_count,
                sandbox_revision=st.revision,
                sandbox_fingerprint=st.content_fingerprint,
                cleared_conversations=payload.clear_conversations,
                sync_status=st,
            )
