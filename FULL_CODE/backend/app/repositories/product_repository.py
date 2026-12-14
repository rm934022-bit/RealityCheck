"""Parameterized SQLite ProductRepository preserving exact attribute and price semantics."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from app.core.exceptions import InvalidFilterError, ResourceNotFoundError
from app.database.connection import sqlite_session
from app.schemas.api import CategoriesResponse, CategorySummary, ProductOut, SubCategoryCount
from app.schemas.catalogue import StockStatus

AttributeOperator = Literal["eq", "gt", "gte", "lt", "lte", "contains", "exists", "missing"]
SortField = Literal["product_id", "price_inr", "mrp_inr", "rating", "review_count", "title"]
SortDirection = Literal["asc", "desc"]

_ALLOWED_SORT_COLUMNS: dict[str, str] = {
    "product_id": "p.product_id",
    "price_inr": "p.price_inr",
    "mrp_inr": "p.mrp_inr",
    "rating": "p.rating",
    "review_count": "p.review_count",
    "title": "p.title",
}


@dataclass(frozen=True)
class AttributeFilter:
    """Structured attribute constraint supporting exact scalar, numeric, boolean, list, and presence checks."""

    key: str
    op: AttributeOperator = "eq"
    value: Any = None


def _row_to_product_out(row: sqlite3.Row) -> ProductOut:
    stock = StockStatus(row["stock_status"])
    return ProductOut(
        product_id=row["product_id"],
        title=row["title"],
        brand=row["brand"],
        product_line=row["product_line"],
        category=row["category"],
        sub_category=row["sub_category"],
        description=row["description"],
        attributes=json.loads(row["attributes_json"]),
        price_inr=int(row["price_inr"]),
        mrp_inr=int(row["mrp_inr"]),
        discount_inr=int(row["discount_inr"]),
        stock_status=stock,
        is_orderable=stock.is_orderable,
        rating=None if row["rating"] is None else float(row["rating"]),
        review_count=int(row["review_count"]),
    )


class ProductRepository:
    """Read-only SQLite ProductRepository enforcing exact matching and parameterized SQL."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get_by_id(self, product_id: str) -> ProductOut | None:
        """Retrieve a single product by exact authoritative product_id."""
        if not isinstance(product_id, str) or not product_id.strip():
            return None
        with sqlite_session(self._db_path, readonly=True) as conn:
            row = conn.execute(
                "SELECT * FROM products p WHERE p.product_id = ?",
                (product_id,),
            ).fetchone()
        return _row_to_product_out(row) if row is not None else None

    def get_by_id_or_raise(self, product_id: str) -> ProductOut:
        """Retrieve a product by exact ID or raise ResourceNotFoundError."""
        product = self.get_by_id(product_id)
        if product is None:
            raise ResourceNotFoundError(
                f"Product {product_id!r} not found in catalogue.",
                details={"product_id": product_id},
            )
        return product

    def get_many_by_ids(self, product_ids: Sequence[str]) -> list[ProductOut]:
        """Hydrate multiple products by exact product_id while preserving input order."""
        cleaned = [pid for pid in dict.fromkeys(product_ids) if isinstance(pid, str) and pid.strip()]
        if not cleaned:
            return []
        by_id: dict[str, ProductOut] = {}
        chunk_size = 400
        with sqlite_session(self._db_path, readonly=True) as conn:
            for start in range(0, len(cleaned), chunk_size):
                chunk = cleaned[start : start + chunk_size]
                placeholders = ", ".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT * FROM products p WHERE p.product_id IN ({placeholders})",
                    tuple(chunk),
                ).fetchall()
                for row in rows:
                    prod = _row_to_product_out(row)
                    by_id[prod.product_id] = prod
        return [by_id[pid] for pid in cleaned if pid in by_id]

    def search_by_exact_title(
        self,
        title: str,
        *,
        case_sensitive: bool = False,
    ) -> list[ProductOut]:
        """Return all product variants sharing an exact title without merging duplicates."""
        if not isinstance(title, str) or not title.strip():
            return []
        with sqlite_session(self._db_path, readonly=True) as conn:
            if case_sensitive:
                rows = conn.execute(
                    "SELECT * FROM products p WHERE p.title = ? ORDER BY p.product_id ASC",
                    (title,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM products p WHERE p.title_lower = ? ORDER BY p.product_id ASC",
                    (title.strip().lower(),),
                ).fetchall()
        return [_row_to_product_out(r) for r in rows]

    def get_by_product_line(
        self,
        product_line: str,
        *,
        brand: str | None = None,
        sub_category: str | None = None,
        include_base_line: bool = True,
    ) -> list[ProductOut]:
        """Retrieve all products belonging to a reliably identified product line (e.g. 'VistaAir', 'Chandni')."""
        cleaned = product_line.strip().lower()
        if not cleaned:
            return []

        clauses: list[str] = []
        params: list[Any] = []
        if include_base_line:
            clauses.append("(p.product_line_lower = ? OR p.base_product_line_lower = ?)")
            params.extend([cleaned, cleaned])
        else:
            clauses.append("p.product_line_lower = ?")
            params.append(cleaned)

        if brand is not None:
            clauses.append("p.brand_lower = ?")
            params.append(brand.strip().lower())
        if sub_category is not None:
            clauses.append("p.sub_category_lower = ?")
            params.append(sub_category.strip().lower())

        where_sql = " AND ".join(clauses)
        sql = f"SELECT * FROM products p WHERE {where_sql} ORDER BY p.price_inr ASC, p.product_id ASC"
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_product_out(r) for r in rows]

    def _build_filter_where_clause(
        self,
        *,
        category: str | None = None,
        sub_category: str | None = None,
        brand: str | None = None,
        product_line: str | None = None,
        exact_title: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        min_price_inclusive: bool = True,
        max_price_inclusive: bool = True,
        stock_status: StockStatus | str | None = None,
        stock_statuses: Sequence[StockStatus | str] | None = None,
        orderable_only: bool = False,
        min_rating: float | None = None,
        max_rating: float | None = None,
        min_rating_inclusive: bool = True,
        max_rating_inclusive: bool = True,
        attribute_filters: Mapping[str, Any] | Sequence[AttributeFilter] | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = ["1 = 1"]
        params: list[Any] = []

        if exact_title is not None:
            clauses.append("p.title_lower = ?")
            params.append(exact_title.strip().lower())

        if category is not None:
            clauses.append("p.category_lower = ?")
            params.append(category.strip().lower())

        if sub_category is not None:
            clauses.append("p.sub_category_lower = ?")
            params.append(sub_category.strip().lower())

        if brand is not None:
            clauses.append("p.brand_lower = ?")
            params.append(brand.strip().lower())

        if product_line is not None:
            pl_clean = product_line.strip().lower()
            clauses.append("(p.product_line_lower = ? OR p.base_product_line_lower = ?)")
            params.extend([pl_clean, pl_clean])

        # Price boundary validation and strict vs inclusive comparison
        if min_price is not None and min_price < 0:
            raise InvalidFilterError("min_price must be >= 0.", details={"min_price": min_price})
        if max_price is not None and max_price < 0:
            raise InvalidFilterError("max_price must be >= 0.", details={"max_price": max_price})
        if min_price is not None and max_price is not None:
            if min_price > max_price:
                raise InvalidFilterError(
                    f"min_price ({min_price}) cannot exceed max_price ({max_price}).",
                    details={"min_price": min_price, "max_price": max_price},
                )
            if min_price == max_price and (not min_price_inclusive or not max_price_inclusive):
                raise InvalidFilterError(
                    "Equal min_price and max_price requires both bounds to be inclusive.",
                    details={"min_price": min_price, "max_price": max_price},
                )

        if min_price is not None:
            op = ">=" if min_price_inclusive else ">"
            clauses.append(f"p.price_inr {op} ?")
            params.append(int(min_price))

        if max_price is not None:
            op = "<=" if max_price_inclusive else "<"
            clauses.append(f"p.price_inr {op} ?")
            params.append(int(max_price))

        # Stock status validation
        normalized_statuses: list[str] = []
        if stock_status is not None:
            s_val = stock_status.value if isinstance(stock_status, StockStatus) else str(stock_status).strip()
            if s_val not in {s.value for s in StockStatus}:
                raise InvalidFilterError(
                    f"Invalid stock_status {stock_status!r}.",
                    details={"allowed": [s.value for s in StockStatus]},
                )
            normalized_statuses.append(s_val)
        if stock_statuses is not None:
            for item in stock_statuses:
                s_val = item.value if isinstance(item, StockStatus) else str(item).strip()
                if s_val not in {s.value for s in StockStatus}:
                    raise InvalidFilterError(
                        f"Invalid stock_status {item!r}.",
                        details={"allowed": [s.value for s in StockStatus]},
                    )
                normalized_statuses.append(s_val)

        if normalized_statuses:
            placeholders = ", ".join("?" for _ in normalized_statuses)
            clauses.append(f"p.stock_status IN ({placeholders})")
            params.extend(normalized_statuses)

        if orderable_only:
            clauses.append("p.stock_status IN ('in_stock', 'low_stock')")

        # Rating bounds (missing rating is NEVER treated as 0.0; NULL rows are excluded when rating bounds apply)
        if min_rating is not None and not (0.0 <= min_rating <= 5.0):
            raise InvalidFilterError("min_rating must be between 0.0 and 5.0.", details={"min_rating": min_rating})
        if max_rating is not None and not (0.0 <= max_rating <= 5.0):
            raise InvalidFilterError("max_rating must be between 0.0 and 5.0.", details={"max_rating": max_rating})
        if min_rating is not None and max_rating is not None and min_rating > max_rating:
            raise InvalidFilterError(
                f"min_rating ({min_rating}) cannot exceed max_rating ({max_rating}).",
                details={"min_rating": min_rating, "max_rating": max_rating},
            )
        if min_rating is not None:
            op = ">=" if min_rating_inclusive else ">"
            clauses.append(f"(p.rating IS NOT NULL AND p.rating {op} ?)")
            params.append(float(min_rating))
        if max_rating is not None:
            op = "<=" if max_rating_inclusive else "<"
            clauses.append(f"(p.rating IS NOT NULL AND p.rating {op} ?)")
            params.append(float(max_rating))

        # Structured attributes filtering (exact semantics: blue != navy, cotton != cotton blend, missing != false)
        normalized_attr_filters: list[AttributeFilter] = []
        if isinstance(attribute_filters, Mapping):
            for k, v in attribute_filters.items():
                normalized_attr_filters.append(AttributeFilter(key=k, op="eq", value=v))
        elif attribute_filters is not None:
            normalized_attr_filters.extend(attribute_filters)

        for af in normalized_attr_filters:
            attr_key = af.key.strip()
            if not attr_key:
                raise InvalidFilterError("Attribute filter key must be non-empty.")

            if af.op == "exists":
                clauses.append(
                    "EXISTS (SELECT 1 FROM product_attributes pa "
                    "WHERE pa.product_id = p.product_id AND pa.attr_key = ? AND pa.value_type != 'null')"
                )
                params.append(attr_key)
            elif af.op == "missing":
                clauses.append(
                    "NOT EXISTS (SELECT 1 FROM product_attributes pa "
                    "WHERE pa.product_id = p.product_id AND pa.attr_key = ?)"
                )
                params.append(attr_key)
            elif af.op == "contains":
                if not isinstance(af.value, str):
                    raise InvalidFilterError("List 'contains' attribute filter currently expects a string item.")
                clauses.append(
                    "EXISTS (SELECT 1 FROM product_attribute_items pai "
                    "WHERE pai.product_id = p.product_id AND pai.attr_key = ? AND pai.str_value_lower = ?)"
                )
                params.extend([attr_key, af.value.strip().lower()])
            elif af.op == "eq":
                if af.value is None:
                    clauses.append(
                        "EXISTS (SELECT 1 FROM product_attributes pa "
                        "WHERE pa.product_id = p.product_id AND pa.attr_key = ? AND pa.value_type = 'null')"
                    )
                    params.append(attr_key)
                elif isinstance(af.value, bool):
                    clauses.append(
                        "EXISTS (SELECT 1 FROM product_attributes pa "
                        "WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                        "AND pa.value_type = 'bool' AND pa.bool_value = ?)"
                    )
                    params.extend([attr_key, 1 if af.value else 0])
                elif isinstance(af.value, (int, float)):
                    clauses.append(
                        "EXISTS (SELECT 1 FROM product_attributes pa "
                        "WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                        "AND pa.value_type IN ('int', 'float') AND ABS(pa.float_value - ?) <= 1e-9)"
                    )
                    params.extend([attr_key, float(af.value)])
                elif isinstance(af.value, str):
                    # Exact normalized string match (not LIKE/substring! 'cotton' != 'cotton blend', 'blue' != 'navy')
                    # Also supports exact membership if the target attribute on that product is a list (e.g. sizes)
                    val_lower = af.value.strip().lower()
                    clauses.append(
                        "("
                        "EXISTS (SELECT 1 FROM product_attributes pa "
                        "WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                        "AND pa.value_type = 'str' AND pa.str_value_lower = ?) "
                        "OR EXISTS (SELECT 1 FROM product_attribute_items pai "
                        "WHERE pai.product_id = p.product_id AND pai.attr_key = ? "
                        "AND pai.str_value_lower = ?)"
                        ")"
                    )
                    params.extend([attr_key, val_lower, attr_key, val_lower])
                else:
                    raise InvalidFilterError(f"Unsupported attribute filter value: {af.value!r}")
            elif af.op in ("gt", "gte", "lt", "lte"):
                if isinstance(af.value, bool) or not isinstance(af.value, (int, float)):
                    raise InvalidFilterError(
                        f"Numeric comparison {af.op!r} requires a numeric value, got {af.value!r}."
                    )
                sql_op = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}[af.op]
                clauses.append(
                    f"EXISTS (SELECT 1 FROM product_attributes pa "
                    f"WHERE pa.product_id = p.product_id AND pa.attr_key = ? "
                    f"AND pa.value_type IN ('int', 'float') AND pa.float_value {sql_op} ?)"
                )
                params.extend([attr_key, float(af.value)])
            else:
                raise InvalidFilterError(f"Unsupported attribute filter operator: {af.op!r}")

        return " AND ".join(clauses), params

    def list_products(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        sort_by: SortField = "product_id",
        sort_dir: SortDirection = "asc",
        **filter_kwargs: Any,
    ) -> tuple[list[ProductOut], int]:
        """List products with bounded pagination, exact parameterized filters, and total match count."""
        if limit < 1 or limit > 500:
            raise InvalidFilterError("limit must be between 1 and 500.", details={"limit": limit})
        if offset < 0:
            raise InvalidFilterError("offset must be >= 0.", details={"offset": offset})
        if sort_by not in _ALLOWED_SORT_COLUMNS:
            raise InvalidFilterError(
                f"Invalid sort_by {sort_by!r}.",
                details={"allowed": sorted(_ALLOWED_SORT_COLUMNS)},
            )
        if sort_dir not in ("asc", "desc"):
            raise InvalidFilterError("sort_dir must be 'asc' or 'desc'.")

        where_sql, params = self._build_filter_where_clause(**filter_kwargs)
        sort_col = _ALLOWED_SORT_COLUMNS[sort_by]
        direction_sql = "ASC" if sort_dir == "asc" else "DESC"
        null_order_sql = "NULLS LAST" if sort_by == "rating" else ""

        count_sql = f"SELECT COUNT(*) AS cnt FROM products p WHERE {where_sql}"
        query_sql = (
            f"SELECT * FROM products p WHERE {where_sql} "
            f"ORDER BY {sort_col} {direction_sql} {null_order_sql}, p.product_id ASC "
            f"LIMIT ? OFFSET ?"
        )
        with sqlite_session(self._db_path, readonly=True) as conn:
            total = int(conn.execute(count_sql, tuple(params)).fetchone()["cnt"])
            rows = conn.execute(query_sql, tuple(params + [limit, offset])).fetchall()

        return [_row_to_product_out(r) for r in rows], total

    def get_cheapest(
        self,
        *,
        limit: int = 5,
        include_ties: bool = False,
        **filter_kwargs: Any,
    ) -> list[ProductOut]:
        """Retrieve cheapest matching products (optionally returning all products tied at the minimum price)."""
        if limit < 1 or limit > 100:
            raise InvalidFilterError("limit must be between 1 and 100.")
        where_sql, params = self._build_filter_where_clause(**filter_kwargs)
        with sqlite_session(self._db_path, readonly=True) as conn:
            if include_ties:
                sql = (
                    f"SELECT * FROM products p WHERE {where_sql} "
                    f"AND p.price_inr = (SELECT MIN(p2.price_inr) FROM products p2 WHERE {where_sql.replace('p.', 'p2.')}) "
                    f"ORDER BY p.product_id ASC"
                )
                # Note: attribute subqueries reference p.product_id, so use two-step min lookup for exactness
                min_row = conn.execute(
                    f"SELECT MIN(p.price_inr) AS min_price FROM products p WHERE {where_sql}",
                    tuple(params),
                ).fetchone()
                if min_row is None or min_row["min_price"] is None:
                    return []
                min_val = int(min_row["min_price"])
                rows = conn.execute(
                    f"SELECT * FROM products p WHERE {where_sql} AND p.price_inr = ? ORDER BY p.product_id ASC",
                    tuple(params + [min_val]),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT * FROM products p WHERE {where_sql} ORDER BY p.price_inr ASC, p.product_id ASC LIMIT ?",
                    tuple(params + [limit]),
                ).fetchall()
        return [_row_to_product_out(r) for r in rows]

    def get_most_expensive(
        self,
        *,
        limit: int = 5,
        include_ties: bool = False,
        **filter_kwargs: Any,
    ) -> list[ProductOut]:
        """Retrieve most expensive matching products (optionally returning all products tied at the maximum price)."""
        if limit < 1 or limit > 100:
            raise InvalidFilterError("limit must be between 1 and 100.")
        where_sql, params = self._build_filter_where_clause(**filter_kwargs)
        with sqlite_session(self._db_path, readonly=True) as conn:
            if include_ties:
                max_row = conn.execute(
                    f"SELECT MAX(p.price_inr) AS max_price FROM products p WHERE {where_sql}",
                    tuple(params),
                ).fetchone()
                if max_row is None or max_row["max_price"] is None:
                    return []
                max_val = int(max_row["max_price"])
                rows = conn.execute(
                    f"SELECT * FROM products p WHERE {where_sql} AND p.price_inr = ? ORDER BY p.product_id ASC",
                    tuple(params + [max_val]),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT * FROM products p WHERE {where_sql} ORDER BY p.price_inr DESC, p.product_id ASC LIMIT ?",
                    tuple(params + [limit]),
                ).fetchall()
        return [_row_to_product_out(r) for r in rows]

    def list_categories(self) -> CategoriesResponse:
        """Return all categories and their nested sub-categories with authoritative product counts."""
        with sqlite_session(self._db_path, readonly=True) as conn:
            rows = conn.execute(
                "SELECT category, sub_category, COUNT(*) AS cnt "
                "FROM products GROUP BY category, sub_category "
                "ORDER BY category ASC, cnt DESC, sub_category ASC"
            ).fetchall()

        grouped: dict[str, list[SubCategoryCount]] = {}
        cat_totals: dict[str, int] = {}
        for r in rows:
            cat = r["category"]
            sub = r["sub_category"]
            cnt = int(r["cnt"])
            grouped.setdefault(cat, []).append(SubCategoryCount(sub_category=sub, product_count=cnt))
            cat_totals[cat] = cat_totals.get(cat, 0) + cnt

        summaries = [
            CategorySummary(
                category=cat,
                product_count=cat_totals[cat],
                sub_category_count=len(subs),
                sub_categories=subs,
            )
            for cat, subs in sorted(grouped.items(), key=lambda kv: (-cat_totals[kv[0]], kv[0]))
        ]
        return CategoriesResponse(
            total_categories=len(summaries),
            total_sub_categories=sum(c.sub_category_count for c in summaries),
            total_products=sum(c.product_count for c in summaries),
            categories=summaries,
        )
